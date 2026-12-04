# Лабораторная работа №5 — OAuth2 Authorization, Library System (вариант v4)

Продолжение [ЛР4](https://github.com/FridayFreeDay/lab4-korolev): та же система в Managed Kubernetes
(Yandex Cloud), но все `/api/**` закрыты token-based авторизацией через OpenID Connect.
Задание — [bmstu-rsoi/lab5-template](https://github.com/bmstu-rsoi/lab5-template).

Система из четырёх сервисов: читатель находит книгу в библиотеке, берёт её в аренду
и возвращает. Количество звёзд рейтинга задаёт, сколько книг можно держать на руках
одновременно.

## Сервисы

| Сервис | Порт | База | Отвечает за |
|---|---|---|---|
| gateway-service | 8080 | — | единая точка входа, оркестрация вызовов |
| reservation-service | 8070 | reservations | брони: кто, что, где, до какой даты |
| library-service | 8060 | libraries | библиотеки, книги, счётчик доступных экземпляров |
| rating-service | 8050 | ratings | рейтинг читателя в звёздах |

Сервисы между собой не общаются — все вызовы идут через gateway.

## API

```
GET  /api/v1/libraries?city=&page=&size=
GET  /api/v1/libraries/{libraryUid}/books?showAll=&page=&size=
GET  /api/v1/reservations
POST /api/v1/reservations
POST /api/v1/reservations/{reservationUid}/return
GET  /api/v1/rating
```

Все методы требуют `Authorization: Bearer <access token>`, иначе — 401. Пользователь берётся
из токена, заголовка `X-User-Name` больше нет.

Полное описание — в [v4/[inst][v4] Library System.yml](<v4/[inst][v4] Library System.yml>).

## Авторизация (ЛР5)

```
newman ──POST /realms/lab5/protocol/openid-connect/token──► Keycloak   (password grant:
       ◄──────────── access_token (JWT, RS256) ───────────           client_id, client_secret,
                                                                       username, password)
newman ──Authorization: Bearer <jwt>──► gateway ──Bearer <jwt>──► library / reservation / rating
                                          │                          │
                                          └── проверка JWT ◄─────────┘ каждый сервис проверяет сам
                                              по JWKs (ключи кешируются, к IdP на каждый запрос не ходим)
```

* **Identity Provider** — Keycloak 26 (чарт `k8s/keycloak`), realm `lab5`, confidential client `rsoi`
  с включённым Direct Access Grants (это и есть Resource Owner Password flow), пользователь `test-max`.
  Realm импортируется при первом старте (`--import-realm`); секрет клиента и пароль пользователя
  подставляются в него из GitHub Secrets.
* **Проверка токена** — `src/auth.py`, одинаковый во всех сервисах (PyJWT + `PyJWKClient`):
  подпись RS256 по ключу из JWKs по `kid`, обязательные `exp` и `iss`, issuer =
  `AUTH_ISSUER`. `aud` не проверяется: у access-токена Keycloak это `account`.
* **401** — нет заголовка, не Bearer, мусор вместо JWT, чужая подпись, истёкший `exp`, чужой issuer,
  нет `preferred_username`. Если недоступен сам JWKs — 503.
* **Пользователь** — claim `preferred_username`.
* gateway проверяет токен до вызова сервисов и передаёт его дальше как есть; отложенные
  запросы в retry-очереди держат токен с собой (TTL access-токена — 1 час).
* `/api/v1/authorize` и `/api/v1/callback` не реализованы: в задании они только исключены
  из авторизации, а тесты используют password flow напрямую у IdP.

В коллекции Postman запрос токена адаптирован под Keycloak: путь
`{{identityProviderUrl}}/realms/lab5/protocol/openid-connect/token` вместо `/oauth/token`
и параметры `client_id` / `client_secret` (Keycloak не принимает `clientId` / `clientSecret`).

## Правила начисления звёзд

Новый читатель получает 75 звёзд. При возврате:

* просрочка — минус 10;
* состояние хуже, чем при выдаче, — минус 10;
* возврат в срок и без ухудшения — плюс 1.

Итоговое значение ограничено диапазоном 1–100.

## Отказоустойчивость

Всё реализовано в gateway-service.

### Circuit Breaker — `gateway-service/src/circuit_breaker.py`

Отдельный breaker на каждый сервис, статистика хранится в памяти шлюза. Через него проходит любой
вызов сервиса (`clients._request`).

| Состояние | Поведение |
|---|---|
| CLOSED | запросы идут в сервис, отказы подряд считаются |
| OPEN | после **3** отказов подряд сервис не вызывается, сразу отдаётся fallback (503) |
| HALF_OPEN | через **5 с** пропускается один пробный запрос: успех закрывает breaker, отказ открывает снова |

Отказом считается сетевая ошибка или 5xx. Ответ 4xx означает, что сервис жив.
Параметры заданы в `gateway-service/src/config.py`.

### Деградация функциональности

* `GET /libraries`, `GET /libraries/{uid}/books`, `GET /rating` — источник критичный, при отказе 503.
  Сообщение для Rating Service — `Bonus Service unavailable`, этого требуют тесты шаблона.
* `GET /reservations` — без Reservation Service отдаётся 503. Без Library Service в `book` и `library`
  остаются только `bookUid` и `libraryUid`.

### Взять книгу — откат

1. Library, Rating и Reservation опрашиваются для проверок. Если хоть один недоступен — 503, и ничего не изменено.
2. Создаётся бронь в Reservation Service.
3. Library Service списывает экземпляр. При ошибке бронь удаляется (`DELETE /api/v1/reservations/{uid}`).
   Если и откат не прошёл, он уходит в очередь повторов.

### Вернуть книгу — очередь повторов (`gateway-service/src/retry_queue.py`)

1. Закрывается бронь в Reservation Service. Если он недоступен — 503.
2. Экземпляр возвращается в Library Service.
3. Меняется рейтинг в Rating Service.

Если на шаге 2 или 3 сервис недоступен, шаг попадает в очередь шлюза (`asyncio.Queue`), а пользователь
сразу получает 204. Фоновый воркер повторяет шаг раз в **10 с**, пока тот не пройдёт.

## Kubernetes

```
Internet ─► Ingress (ingress-nginx, статический IP)
              ├─ /realms ─► keycloak:8080 ────────────────────────┐
              └─ /       ─► gateway:8080                           │
                              ├─► library:8060     ─┐              │
                              ├─► reservation:8070 ─┼─► postgres:5432 (базы libraries / reservations /
                              └─► rating:8050      ─┘                  ratings / keycloak)
                                  (JWKs: keycloak:8080/realms/lab5/.../certs)
```

Наружу из Keycloak публикуются только OIDC-эндпоинты realm (`/realms/...`), консоль `/admin` — нет.

Всё живёт в namespace `test`. Наружу открыт только Ingress, остальные Service — ClusterIP.

### Универсальный чарт `k8s/service`

Один чарт на все четыре сервиса: Deployment + Service + (опционально) Ingress. Сервисы отличаются только
файлом `k8s/values/<service>.yaml`:

| values | что задаёт |
|---|---|
| `name` | имя Deployment/Service и label `app.kubernetes.io/name` |
| `port` | порт контейнера и Service, переменная `PORT` |
| `env` | обычные переменные: `AUTH_JWKS_URL`, `AUTH_ISSUER` (задаётся в CI), у gateway — адреса сервисов |
| `database.name` | своя база сервиса; `DATABASE_URL` собирается из пароля в Secret `postgres` |
| `ingress.enabled` | включено только у gateway |

Liveness и readiness — `GET /manage/health`. Readiness решает, попадает ли под в endpoints Service:
пока rating не готов, gateway получает отказ соединения и отдаёт fallback.

### Postgres — `k8s/postgres`

Один StatefulSet `postgres:14` с PVC. Init-скрипты из `k8s/postgres/files` создают роль `program`
(пароль из Secret) и четыре базы — три сервисные и `keycloak`. Скрипты выполняются только на пустом томе, поэтому смена пароля
после первого запуска делается через `ALTER ROLE`, а не через Secret.

### CI — `.github/workflows/classroom.yml`

1. unit-тесты;
2. `docker compose build --push` → `cr.yandex/<registry>/lab5-<service>:<sha коммита>` (Yandex Container Registry; ноды скачивают образы через сервисный аккаунт с ролью `container-registry.images.puller`);
3. Postgres и Keycloak пересоздаются с чистой базой, затем каждый сервис —
   `k8s/service -f k8s/values/<svc>.yaml` с тегом образа = SHA и `AUTH_ISSUER=<serviceUrl>/realms/lab5`;
4. прогрев через ingress (OIDC metadata → 200, `/api/v1/libraries` без токена → 401);
5. пароль пользователя и секрет клиента подставляются в рабочую копию `environment.json` на раннере,
   затем autograding (`newman run` коллекции v4).

Секреты репозитория: `KUBE_CONFIG`, `IMAGE_REGISTRY`, `YC_REGISTRY_KEY` (JSON-ключ SA с ролью `container-registry.images.pusher`), `POSTGRES_PASSWORD`,
`POSTGRES_PROGRAM_PASSWORD`, `KEYCLOAK_ADMIN_PASSWORD`, `KEYCLOAK_CLIENT_SECRET`, `TEST_USER_PASSWORD`.

## Запуск локально

```shell
docker compose up -d --build
```

В docker compose Keycloak нет — для полного сценария с авторизацией используется kind
(те же чарты, ingress-nginx на `localhost:80`).

Порт Postgres можно переопределить через `POSTGRES_PORT` в `.env` (см. `.env.example`),
если 5432 на машине уже занят.

Справочные данные варианта library-service заводит сам при старте, отдельного
init-скрипта для них нет.

## Тесты

Unit-тесты идут на настоящем Postgres и используют базы `*_test`, поэтому не задевают
данные, на которых работает коллекция Postman.

```shell
export PG=postgresql+psycopg://program:test@localhost:5432
(cd library-service     && TEST_DATABASE_URL=$PG/libraries_test    python -m pytest)
(cd reservation-service && TEST_DATABASE_URL=$PG/reservations_test python -m pytest)
(cd rating-service      && TEST_DATABASE_URL=$PG/ratings_test      python -m pytest)
(cd gateway-service     && python -m pytest)
```

Тестам gateway база не нужна — он ходит только по HTTP, и в тестах этот транспорт
подменяется заглушкой.

Токены в unit-тестах подписываются своим RSA-ключом (`tests/tokens.py`), фикстура в `conftest.py`
подставляет его вместо ключа из JWKs. `tests/test_auth.py` проверяет все случаи 401 и выбор ключа
из JWK Set по `kid`.

Интеграционные — коллекция Postman из шаблона: для каждого метода запрос без токена (401)
и с токеном. Нужен `newman`; в `v4/postman/environment.json` — адрес Ingress, пароль и секрет клиента
вписываются локально и не коммитятся.

```shell
newman run -e v4/postman/environment.json v4/postman/collection.json
```

## Замечания

* Init-скрипты Postgres выполняются только на пустом томе — после правок в `postgres/`
  нужен `docker compose down -v`.
* Postgres — ровно 14: Keycloak 26 требует не ниже 14-й, а начиная с 15-й роль, не владеющая
  базой, теряет право создавать таблицы в схеме `public` (роль `program` пишет во все четыре базы).
