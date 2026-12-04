# Проектирование базы данных

## Выбор СУБД

Для учебной CRM выбрана SQLite — реляционная СУБД, не требующая отдельного сервера и удобная для локального запуска. Доступ к данным организован через SQLAlchemy ORM. Управление версиями структуры выполняется Alembic.

## Сущности и атрибуты

| Таблица | Поля и типы | Назначение |
|---|---|---|
| `users` | `id INTEGER PK`, `full_name VARCHAR(120) NOT NULL`, `email VARCHAR(255) NOT NULL UNIQUE`, `password_hash VARCHAR(255) NOT NULL`, `role VARCHAR(20) NOT NULL`, `is_active BOOLEAN NOT NULL`, `created_at DATETIME NOT NULL` | Учётные записи, роли и состояние пользователей |
| `clients` | `id INTEGER PK`, `name VARCHAR(160) NOT NULL`, `company VARCHAR(160)`, `email VARCHAR(255)`, `phone VARCHAR(40)`, `notes TEXT`, `created_at DATETIME NOT NULL` | Клиентская база |
| `deals` | `id INTEGER PK`, `title VARCHAR(180) NOT NULL`, `client_id INTEGER FK NOT NULL`, `owner_id INTEGER FK NOT NULL`, `amount NUMERIC(12,2) NOT NULL`, `status VARCHAR(30) NOT NULL`, `description TEXT`, `created_at DATETIME NOT NULL` | Сделки компании |
| `tasks` | `id INTEGER PK`, `title VARCHAR(180) NOT NULL`, `description TEXT`, `assignee_id INTEGER FK NOT NULL`, `due_date DATE`, `status VARCHAR(30) NOT NULL`, `created_at DATETIME NOT NULL` | Задачи сотрудников |

`PK` — первичный ключ, `FK` — внешний ключ. Пароли в открытом виде не хранятся: в `password_hash` записывается результат хеширования Argon2.

## Связи

- Один пользователь может быть ответственным за несколько сделок (USERS 1:N DEALS).
- Один пользователь может иметь несколько назначенных задач (USERS 1:N TASKS).
- Один клиент может иметь несколько сделок (CLIENTS 1:N DEALS).

В текущей модели связь «сотрудник — задача» реализована через `tasks.assignee_id`; отдельная таблица связей многие-ко-многим не требуется, поскольку каждая задача назначается одному ответственному.

## ER-диаграмма

```mermaid
erDiagram
  USERS ||--o{ DEALS : owns
  USERS ||--o{ TASKS : assigned
  CLIENTS ||--o{ DEALS : has
  USERS {
    int id PK
    string full_name
    string email UK
    string password_hash
    string role
    boolean is_active
    datetime created_at
  }
  CLIENTS {
    int id PK
    string name
    string company
    string email
    string phone
    text notes
    datetime created_at
  }
  DEALS {
    int id PK
    string title
    int client_id FK
    int owner_id FK
    decimal amount
    string status
    text description
    datetime created_at
  }
  TASKS {
    int id PK
    string title
    text description
    int assignee_id FK
    date due_date
    string status
    datetime created_at
  }
```

## Нормализация

Сведения о пользователях, клиентах, сделках и задачах хранятся в отдельных таблицах. Сделка содержит внешние ключи `client_id` и `owner_id`, а не копии имени и контактных данных клиента или сотрудника. Задача хранит `assignee_id`, а сведения об исполнителе берутся из `users`. Это уменьшает дублирование и аномалии обновления. В рамках выбранной модели неключевые атрибуты описывают сущность своей таблицы и зависят от её первичного ключа; структура спроектирована с ориентацией на третью нормальную форму (3НФ).

## Индексы и ограничения

- `users.email` — уникальный индекс для запрета повторной регистрации и быстрого поиска пользователя.
- `clients.name`, `clients.email` — индексы для поиска; дополнительно создан составной индекс `ix_clients_name_email`.
- `deals.title`, `deals.client_id`, `deals.owner_id` — индексы для поиска и выборки сделок по клиенту и ответственному.
- `tasks.assignee_id` — индекс для получения списка задач конкретного сотрудника.
- Внешние ключи связывают сделки с клиентами и пользователями, задачи — с пользователями.
- Обязательные поля имеют `NOT NULL`; email пользователя уникален (`UNIQUE`).
- CHECK-ограничения допускают роли `admin` и `employee`, заданные статусы сделок и задач, а также запрещают отрицательную сумму сделки.
- Для SQLite включён режим `PRAGMA foreign_keys=ON`, чтобы внешние ключи проверялись самой СУБД.

## Миграции

Версии схемы хранятся в каталоге `alembic/versions`. Миграция `0001_initial` создаёт исходные таблицы и индексы, миграция `0002_integrity` добавляет CHECK-ограничения целостности. Новые изменения оформляются отдельными ревизиями Alembic. Перед применением миграций к рабочей базе создаётся резервная копия. Для новой базы используется `alembic upgrade head`. Для базы предыдущей версии, уже содержащей исходные таблицы, после резервного копирования выполняется `alembic stamp 0001_initial`, затем `alembic upgrade head`.
