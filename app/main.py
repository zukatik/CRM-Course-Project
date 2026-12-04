import os
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal, InvalidOperation
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session, joinedload
from starlette.middleware.sessions import SessionMiddleware
from .database import get_db, SessionLocal
from .models import User, Client, Deal, Task
from .security import hash_password, verify_password, current_user, require_admin

DEAL_STATUSES = ("Новая", "В работе", "Успешно", "Отменена")
TASK_STATUSES = ("К выполнению", "В работе", "Выполнена")

@asynccontextmanager
async def lifespan(app: FastAPI):
    with SessionLocal() as db:
        admin = db.scalar(select(User).where(User.email == "admin@crm.local"))
        if not admin:
            admin = User(full_name="Администратор", email="admin@crm.local", password_hash=hash_password("Admin123!"), role="admin")
            db.add(admin); db.commit(); db.refresh(admin)
        if not db.scalar(select(Client).limit(1)):
            c1=Client(name="Анна Смирнова",company="ООО Альфа",email="a.smirnova@example.com",phone="+7 900 111-22-33",notes="Первичный контакт")
            c2=Client(name="Иван Петров",company="ИП Петров",email="i.petrov@example.com",phone="+7 900 222-33-44")
            c3=Client(name="Мария Волкова",company="Студия Вектор",email="m.volkova@example.com",phone="+7 900 333-44-55")
            db.add_all([c1,c2,c3]);db.commit();db.refresh(c1);db.refresh(c2)
            db.add_all([Deal(title="Разработка корпоративного сайта",client_id=c1.id,owner_id=admin.id,amount=185000,status="В работе"),Deal(title="Техническая поддержка",client_id=c2.id,owner_id=admin.id,amount=45000,status="Новая"),Task(title="Подготовить коммерческое предложение",description="Согласовать состав и стоимость работ",assignee_id=admin.id,status="В работе")]);db.commit()
    yield

app=FastAPI(title="CRM System API",version="1.2.0",description="REST API внутренней CRM-системы компании с ролевым разграничением доступа",lifespan=lifespan)
app.add_middleware(SessionMiddleware,secret_key=os.getenv("SECRET_KEY","dev-only-change-this-secret-key"),same_site="lax",https_only=False)
app.mount("/static",StaticFiles(directory="app/static"),name="static")
templates=Jinja2Templates(directory="app/templates")

@app.get("/",response_class=HTMLResponse)
def index(request:Request): return templates.TemplateResponse("index.html",{"request":request})
@app.get("/api/health")
def health(): return {"status":"ok","service":"CRM System"}

@app.post("/api/auth/login")
async def login(request:Request,db:Session=Depends(get_db)):
    d=await request.json();email=str(d.get("email","")).strip().lower();password=str(d.get("password",""));u=db.scalar(select(User).where(User.email==email))
    if not u or not u.is_active or not verify_password(password,u.password_hash): raise HTTPException(401,"Неверный email или пароль")
    request.session.clear();request.session["user_id"]=u.id
    return {"id":u.id,"name":u.full_name,"email":u.email,"role":u.role}
@app.post("/api/auth/logout")
def logout(request:Request): request.session.clear();return {"message":"Выход выполнен"}
@app.get("/api/auth/me")
def me(request:Request,db:Session=Depends(get_db)):
    u=current_user(request,db);return {"id":u.id,"name":u.full_name,"email":u.email,"role":u.role}
@app.post("/api/auth/register",status_code=201)
async def register(request:Request,db:Session=Depends(get_db)):
    d=await request.json();name=str(d.get("full_name","")).strip();email=str(d.get("email","")).strip().lower();password=str(d.get("password",""))
    if len(name)<2 or "@" not in email or len(password)<8: raise HTTPException(422,"Укажите имя, корректный email и пароль не короче 8 символов")
    if db.scalar(select(User).where(User.email==email)): raise HTTPException(409,"Пользователь с таким email уже существует")
    u=User(full_name=name,email=email,password_hash=hash_password(password),role="employee");db.add(u);db.commit();db.refresh(u)
    return {"id":u.id,"name":u.full_name,"email":u.email,"role":u.role}

def client_dict(x): return {"id":x.id,"name":x.name,"company":x.company,"email":x.email,"phone":x.phone,"notes":x.notes,"created_at":x.created_at.isoformat()}
def deal_dict(x): return {"id":x.id,"title":x.title,"client_id":x.client_id,"client_name":x.client.name if x.client else "—","owner_id":x.owner_id,"owner_name":x.owner.full_name if x.owner else "—","amount":float(x.amount or 0),"status":x.status,"description":x.description,"created_at":x.created_at.isoformat()}
def task_dict(x): return {"id":x.id,"title":x.title,"description":x.description,"assignee_id":x.assignee_id,"assignee_name":x.assignee.full_name if x.assignee else "—","due_date":x.due_date.isoformat() if x.due_date else None,"status":x.status}
def owned_deal(db,user,item_id):
    x=db.scalar(select(Deal).options(joinedload(Deal.client),joinedload(Deal.owner)).where(Deal.id==item_id))
    if not x: raise HTTPException(404,"Сделка не найдена")
    if user.role!="admin" and x.owner_id!=user.id: raise HTTPException(403,"Можно работать только со своими сделками")
    return x
def owned_task(db,user,item_id):
    x=db.scalar(select(Task).options(joinedload(Task.assignee)).where(Task.id==item_id))
    if not x: raise HTTPException(404,"Задача не найдена")
    if user.role!="admin" and x.assignee_id!=user.id: raise HTTPException(403,"Можно работать только со своими задачами")
    return x

@app.get("/api/dashboard")
def dashboard(request:Request,db:Session=Depends(get_db)):
    u=current_user(request,db);admin=u.role=="admin"
    deal_q=select(Deal).options(joinedload(Deal.client),joinedload(Deal.owner)).order_by(Deal.created_at.desc())
    task_q=select(Task)
    if not admin: deal_q=deal_q.where(Deal.owner_id==u.id);task_q=task_q.where(Task.assignee_id==u.id)
    deals=db.scalars(deal_q.limit(5)).all()
    return {"clients":db.scalar(select(func.count(Client.id))) or 0,"deals":db.scalar(select(func.count(Deal.id)).where(True if admin else Deal.owner_id==u.id)) or 0,"tasks":db.scalar(select(func.count(Task.id)).where(True if admin else Task.assignee_id==u.id)) or 0,"open_deals":db.scalar(select(func.count(Deal.id)).where(Deal.status.notin_(["Успешно","Отменена"]),*([] if admin else [Deal.owner_id==u.id]))) or 0,"recent_deals":[deal_dict(x) for x in deals],"user":{"name":u.full_name,"role":u.role}}

@app.get("/api/clients")
def list_clients(request:Request,q:str="",page:int=1,limit:int=10,db:Session=Depends(get_db)):
    current_user(request,db);page=max(1,page);limit=min(max(1,limit),100);stmt=select(Client)
    if q.strip():
        t=f"%{q.strip()}%";stmt=stmt.where(or_(Client.name.ilike(t),Client.company.ilike(t),Client.email.ilike(t),Client.phone.ilike(t)))
    total=db.scalar(select(func.count()).select_from(stmt.subquery())) or 0;rows=db.scalars(stmt.order_by(Client.created_at.desc()).offset((page-1)*limit).limit(limit)).all()
    return {"items":[client_dict(x) for x in rows],"total":total,"page":page,"pages":max(1,(total+limit-1)//limit)}
@app.post("/api/clients",status_code=201)
async def create_client(request:Request,db:Session=Depends(get_db)):
    current_user(request,db);d=await request.json();name=str(d.get("name","")).strip()
    if len(name)<2: raise HTTPException(422,"Имя клиента должно содержать не менее 2 символов")
    x=Client(name=name,company=d.get("company"),email=d.get("email"),phone=d.get("phone"),notes=d.get("notes"));db.add(x);db.commit();db.refresh(x);return client_dict(x)
@app.put("/api/clients/{item_id}")
async def update_client(item_id:int,request:Request,db:Session=Depends(get_db)):
    current_user(request,db);x=db.get(Client,item_id)
    if not x: raise HTTPException(404,"Клиент не найден")
    d=await request.json();name=str(d.get("name",x.name)).strip()
    if len(name)<2: raise HTTPException(422,"Некорректное имя клиента")
    for k in ("name","company","email","phone","notes"):
        if k in d:setattr(x,k,name if k=="name" else d[k])
    db.commit();db.refresh(x);return client_dict(x)
@app.delete("/api/clients/{item_id}")
def delete_client(item_id:int,request:Request,db:Session=Depends(get_db)):
    u=current_user(request,db);require_admin(u);x=db.get(Client,item_id)
    if not x:raise HTTPException(404,"Клиент не найден")
    db.delete(x);db.commit();return {"message":"Клиент удалён"}

@app.get("/api/deals")
def list_deals(request:Request,q:str="",status_filter:str="",db:Session=Depends(get_db)):
    u=current_user(request,db);stmt=select(Deal).options(joinedload(Deal.client),joinedload(Deal.owner))
    if u.role!="admin":stmt=stmt.where(Deal.owner_id==u.id)
    if q:stmt=stmt.join(Client).where(or_(Deal.title.ilike(f"%{q}%"),Client.name.ilike(f"%{q}%")))
    if status_filter:stmt=stmt.where(Deal.status==status_filter)
    return [deal_dict(x) for x in db.scalars(stmt.order_by(Deal.created_at.desc())).all()]
@app.post("/api/deals",status_code=201)
async def create_deal(request:Request,db:Session=Depends(get_db)):
    u=current_user(request,db);d=await request.json()
    try:amount=Decimal(str(d.get("amount",0)))
    except InvalidOperation:raise HTTPException(422,"Некорректная сумма")
    cid=int(d.get("client_id",0))
    if amount<0:raise HTTPException(422,"Сумма не может быть отрицательной")
    if not db.get(Client,cid):raise HTTPException(422,"Выберите существующего клиента")
    status_value=d.get("status","Новая")
    if status_value not in DEAL_STATUSES:raise HTTPException(422,"Недопустимый статус сделки")
    title=str(d.get("title","")).strip()
    if len(title)<2:raise HTTPException(422,"Название сделки слишком короткое")
    x=Deal(title=title,client_id=cid,owner_id=u.id,amount=amount,status=status_value,description=d.get("description"));db.add(x);db.commit();return deal_dict(db.scalar(select(Deal).options(joinedload(Deal.client),joinedload(Deal.owner)).where(Deal.id==x.id)))
@app.put("/api/deals/{item_id}")
async def update_deal(item_id:int,request:Request,db:Session=Depends(get_db)):
    u=current_user(request,db);x=owned_deal(db,u,item_id);d=await request.json()
    if u.role=="admin":
        for k in ("title","status","description"):
            if k in d:setattr(x,k,d[k])
        if "status" in d and d["status"] not in DEAL_STATUSES:raise HTTPException(422,"Недопустимый статус сделки")
        if "client_id" in d:
            if not db.get(Client,int(d["client_id"])):raise HTTPException(422,"Клиент не найден")
            x.client_id=int(d["client_id"])
        if "amount" in d:
            try:x.amount=Decimal(str(d["amount"]))
            except InvalidOperation:raise HTTPException(422,"Некорректная сумма")
            if x.amount<0:raise HTTPException(422,"Сумма не может быть отрицательной")
    else:
        if set(d)-{"status"}:raise HTTPException(403,"Сотрудник может изменять только статус своей сделки")
        if d.get("status") not in DEAL_STATUSES:raise HTTPException(422,"Недопустимый статус")
        x.status=d["status"]
    db.commit();return deal_dict(db.scalar(select(Deal).options(joinedload(Deal.client),joinedload(Deal.owner)).where(Deal.id==item_id)))
@app.delete("/api/deals/{item_id}")
def delete_deal(item_id:int,request:Request,db:Session=Depends(get_db)):
    u=current_user(request,db);require_admin(u);x=db.get(Deal,item_id)
    if not x:raise HTTPException(404,"Сделка не найдена")
    db.delete(x);db.commit();return {"message":"Сделка удалена"}

@app.get("/api/tasks")
def list_tasks(request:Request,db:Session=Depends(get_db)):
    u=current_user(request,db);stmt=select(Task).options(joinedload(Task.assignee))
    if u.role!="admin":stmt=stmt.where(Task.assignee_id==u.id)
    return [task_dict(x) for x in db.scalars(stmt.order_by(Task.due_date)).all()]
@app.post("/api/tasks",status_code=201)
async def create_task(request:Request,db:Session=Depends(get_db)):
    u=current_user(request,db);d=await request.json();assignee_id=int(d.get("assignee_id") or u.id)
    if u.role!="admin" and assignee_id!=u.id:raise HTTPException(403,"Сотрудник может назначать задачи только себе")
    if not db.get(User,assignee_id):raise HTTPException(422,"Сотрудник не найден")
    due=date.fromisoformat(d["due_date"]) if d.get("due_date") else None;title=str(d.get("title","")).strip()
    if len(title)<2:raise HTTPException(422,"Название задачи слишком короткое")
    status_value=d.get("status","К выполнению")
    if status_value not in TASK_STATUSES:raise HTTPException(422,"Недопустимый статус задачи")
    x=Task(title=title,description=d.get("description"),assignee_id=assignee_id,due_date=due,status=status_value);db.add(x);db.commit();return task_dict(db.scalar(select(Task).options(joinedload(Task.assignee)).where(Task.id==x.id)))
@app.put("/api/tasks/{item_id}")
async def update_task(item_id:int,request:Request,db:Session=Depends(get_db)):
    u=current_user(request,db);x=owned_task(db,u,item_id);d=await request.json()
    if u.role=="admin":
        for k in ("title","description","status"):
            if k in d:setattr(x,k,d[k])
        if "status" in d and d["status"] not in TASK_STATUSES:raise HTTPException(422,"Недопустимый статус задачи")
        if "due_date" in d:x.due_date=date.fromisoformat(d["due_date"]) if d["due_date"] else None
        if "assignee_id" in d:
            if not db.get(User,int(d["assignee_id"])):raise HTTPException(422,"Сотрудник не найден")
            x.assignee_id=int(d["assignee_id"])
    else:
        if set(d)!={"status"}:raise HTTPException(403,"Сотрудник может изменять только статус своей задачи")
        if d["status"] not in TASK_STATUSES:raise HTTPException(422,"Недопустимый статус")
        x.status=d["status"]
    db.commit();return task_dict(db.scalar(select(Task).options(joinedload(Task.assignee)).where(Task.id==item_id)))
@app.delete("/api/tasks/{item_id}")
def delete_task(item_id:int,request:Request,db:Session=Depends(get_db)):
    u=current_user(request,db);require_admin(u);x=db.get(Task,item_id)
    if not x:raise HTTPException(404,"Задача не найдена")
    db.delete(x);db.commit();return {"message":"Задача удалена"}

@app.get("/api/users")
def list_users(request:Request,db:Session=Depends(get_db)):
    require_admin(current_user(request,db));return [{"id":x.id,"name":x.full_name,"email":x.email,"role":x.role,"is_active":x.is_active} for x in db.scalars(select(User).order_by(User.full_name)).all()]
@app.patch("/api/users/{item_id}/role")
async def change_role(item_id:int,request:Request,db:Session=Depends(get_db)):
    u=current_user(request,db);require_admin(u);target=db.get(User,item_id)
    if not target:raise HTTPException(404,"Пользователь не найден")
    d=await request.json();role=d.get("role")
    if role not in ("admin","employee"):raise HTTPException(422,"Недопустимая роль")
    if target.id==u.id and role!="admin":raise HTTPException(400,"Нельзя снять роль администратора с собственной учётной записи")
    target.role=role;db.commit();return {"id":target.id,"role":target.role}
@app.patch("/api/users/{item_id}/active")
async def change_active(item_id:int,request:Request,db:Session=Depends(get_db)):
    u=current_user(request,db);require_admin(u);target=db.get(User,item_id)
    if not target:raise HTTPException(404,"Пользователь не найден")
    if target.id==u.id:raise HTTPException(400,"Нельзя отключить собственную учётную запись")
    target.is_active=bool((await request.json()).get("is_active"));db.commit();return {"id":target.id,"is_active":target.is_active}
