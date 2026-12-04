from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_health():
    response = client.get('/api/health')
    assert response.status_code == 200
    assert response.json()['status'] == 'ok'

def test_login_and_dashboard():
    response = client.post('/api/auth/login', json={'email':'admin@crm.local','password':'Admin123!'})
    assert response.status_code == 200
    assert response.json()['role'] == 'admin'
    assert client.get('/api/dashboard').status_code == 200

def test_employee_permissions():
    # Самостоятельная регистрация всегда создаёт сотрудника, а не администратора.
    reg = client.post('/api/auth/register', json={
        'full_name': 'Тестовый сотрудник',
        'email': 'employee-test@example.com',
        'password': 'Employee123!'
    })
    assert reg.status_code in (201, 409)
    login = client.post('/api/auth/login', json={
        'email': 'employee-test@example.com',
        'password': 'Employee123!'
    })
    assert login.status_code == 200
    assert login.json()['role'] == 'employee'
    assert client.get('/api/users').status_code == 403
    assert client.patch('/api/users/1/role', json={'role': 'admin'}).status_code == 403
    assert client.delete('/api/clients/1').status_code == 403
    assert client.delete('/api/deals/1').status_code == 403
    assert client.delete('/api/tasks/1').status_code == 403


def test_invalid_status_values_are_rejected():
    # Проверяем серверную валидацию: недопустимые статусы не должны попадать в БД.
    login = client.post('/api/auth/login', json={'email':'admin@crm.local','password':'Admin123!'})
    assert login.status_code == 200
    response = client.post('/api/tasks', json={
        'title': 'Тестовая задача с неверным статусом',
        'status': 'Неизвестный статус',
    })
    assert response.status_code == 422
