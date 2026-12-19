# CI/CD, GitHub Actions y despliegue — ReservaU PSet 4

Este documento explica cómo está configurado el pipeline, los ambientes, el despliegue en Render y el rollback.

## 1. Archivos

| Archivo | Qué hace |
|---|---|
| `.github/workflows/ci.yml` | Jobs `origen`, `calidad`, `punta_a_punta`, `publicar`, `desplegar` y `humo` |
| `.github/workflows/rollback.yml` | Rollback manual de producción por SHA, sin reconstruir imágenes |
| `implementacion/ruff.toml` | Reglas de ruff que revisa el job `calidad` |

## 2. Cuándo corre cada job

| Job | PR a dev | PR a main | Push a dev | Push a main |
|---|---|---|---|---|
| origen | – | ✔ (falla si la rama no es `dev`) | – | – |
| calidad | ✔ | ✔ | ✔ | ✔ |
| punta_a_punta | ✔ | ✔ | ✔ | ✔ |
| publicar | – | – | ✔ (tags `SHA` y `dev`) | ✔ (tags `SHA` y `prod`) |
| desplegar | – | – | ✔ ambiente `dev`, automático | ✔ ambiente `prod`, con aprobación |
| humo | – | – | ✔ | ✔ |

Un PR nunca publica imágenes ni despliega: `publicar`, `desplegar` y `humo` solo corren con `push`.

## 3. Imágenes en GHCR

- `ghcr.io/jjsilva21/reservau-api:<sha>` y `ghcr.io/jjsilva21/reservau-api:<dev|prod>`
- `ghcr.io/jjsilva21/reservau-web:<sha>` y `ghcr.io/jjsilva21/reservau-web:<dev|prod>`

**No se borran imágenes**: el rollback las necesita.

Las imágenes son públicas para que Render pueda descargarlas sin credencial. Si fueran privadas, Render necesitaría una credencial de ghcr.io con un token que tenga `read:packages`.

## 4. GitHub Environments

| Ambiente | Rama | Protección |
|---|---|---|
| `dev` | Solo `dev` | Ninguna (despliegue automático) |
| `prod` | Solo `main` | *Required reviewers* con todos los integrantes y **Prevent self-review** activado |

### Secretos y variables por ambiente

Se configuran en cada ambiente, no en el repositorio.

| Nombre | Tipo | dev | prod |
|---|---|---|---|
| `RENDER_DEPLOY_HOOK_API` | Secret | Deploy hook de `reservau-apidev` | Deploy hook de `reservau-apiprod` |
| `RENDER_DEPLOY_HOOK_WEB` | Secret | Deploy hook de `reservau-webdev` | Deploy hook de `reservau-webprod` |
| `API_URL` | Variable | URL de `reservau-apidev` | URL de `reservau-apiprod` |
| `WEB_URL` | Variable | URL de `reservau-webdev` | URL de `reservau-webprod` |

El deploy hook está en Render → servicio → *Settings* → *Deploy Hook*. Es secreto.

## 5. Render

Todos los servicios son **Existing Image**, plan **Free**.

| Servicio | Imagen | Variables de entorno | Health check |
|---|---|---|---|
| `reservau-apidev` | `ghcr.io/jjsilva21/reservau-api:dev` | `RESERVAU_BACKEND=postgres`, `DATABASE_URL` (base dev), `APP_ENV=dev` | `/health` |
| `reservau-webdev` | `ghcr.io/jjsilva21/reservau-web:dev` | `API_URL` (URL de la API dev), `APP_ENV=dev` | – |
| `reservau-apiprod` | `ghcr.io/jjsilva21/reservau-api:prod` | `RESERVAU_BACKEND=postgres`, `DATABASE_URL` (base prod), `APP_ENV=prod` | `/health` |
| `reservau-webprod` | `ghcr.io/jjsilva21/reservau-web:prod` | `API_URL` (URL de la API prod), `APP_ENV=prod` | – |

Cada ambiente tiene su propia base de datos. Render da una base gratuita por cuenta, así que las dos bases están en cuentas distintas. El ambiente cuya base está en otra cuenta usa su **External Database URL**.

`PORT` lo pone Render automáticamente; los dos Dockerfiles escuchan en `$PORT`.

## 6. Protección de ramas

- `dev`: exige los checks `calidad` y `punta_a_punta`.
- `main`: exige los checks `origen`, `calidad` y `punta_a_punta`.

## 7. Rollback

Siempre se hace con el workflow, nunca desde el panel de Render.

1. Actions → **Rollback** → *Run workflow*.
2. Escribir el SHA completo de la versión a recuperar.
3. Otro integrante aprueba el ambiente `prod`.
4. El workflow mueve el tag `prod` a ese SHA, despliega con `imgURL` sin reconstruir y corre `humo`.
5. Para volver a la última versión de `main`, se corre otra vez el workflow **Rollback** con el SHA del último commit de `main`. No hace falta un push ni reconstruir: la imagen de ese SHA ya existe en ghcr.io, y el despliegue también pasa por la aprobación de `prod` y por `humo`.