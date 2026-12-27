# Running in Docker (e.g. a Raspberry Pi 4 behind nginx)

The container is only a small web server; the 3D is rendered in the browser of the device from which you open the app.

## Starting

1. Copy the whole `sim3d` folder to the server, for example from a Mac:

       rsync -av --exclude __pycache__ ~/Downloads/vinyl-setup-analyzer/sim3d/ pi@rpi4:turntable-sim3d/

2. On the server:

       cd turntable-sim3d
       cp .env.example .env          # set at least SIM3D_ALLOWED_HOSTS
       docker compose up -d --build
       docker compose logs sim3d     # prints the number of measurements and models

3. nginx: an example is in `docker/nginx-turntable.conf` (a subdomain or a subdirectory).

## Folders outside the container

| folder on the server | in the container | contents |
|---|---|---|
| `./data` (`SIM3D_DATA_DIR`) | `/data` (read-only) | `history.json`, `setup.json` from the calibrator |
| `./models-extra` (`SIM3D_MODELS_DIR`) | `/models` (read-only) | additional or modified models `*.json` |
| `./models-users` (`SIM3D_USER_MODELS_DIR`) | `/models-users` (**read and write**) | models that users published in the app |

The measurements do not get to the server by themselves. After a new measurement send them from the Mac:

    rsync -av ~/.vinyl-setup-analyzer/history.json ~/.vinyl-setup-analyzer/setup.json pi@rpi4:turntable-sim3d/data/

After changing the measurements or models it is enough to reload the page, the container does not need to be restarted.

For the next update of the app add `--exclude .env --exclude data --exclude models-extra` to the rsync from step 1
so that the settings and the measurements on the server are not overwritten, and then run `docker compose up -d --build` again.
(Add `--exclude models-users` too so that the models published by users are not overwritten.)

## Shared user models

In the app (the **Custom models** button) a user uploads a model of a turntable, arm, headshell or cartridge created by their LLM;
the model is first stored only in their browser. When they are satisfied, the **Publish on server** button saves it to `models-users/`
and all users of the server see it and can use it (it is marked “shared” in the selector).

The `models-users` folder must exist and be writable for `SIM3D_UID`, otherwise publishing is disabled (the reason is in
`docker compose logs sim3d` and in the app dialog):

    mkdir -p models-users && sudo chown "$(id -u):$(id -g)" models-users    # or SIM3D_UID:SIM3D_GID from .env

* **Checking.** The browser checks the model thoroughly before sending it; the server checks the shape, the id, the part types, the number ranges and
  the limits (a model max. 3 MB, max. 300 models and 150 MB in total). A model is only JSON data, nothing is run from it. The browsers of other
  users check a shared model again before use and hide a faulty one.
* **Ownership without logging in.** On publishing, the browser gets a random token (the server remembers only its hash in the file
  `*.meta`). Only with it can the model be updated or removed, so a foreign user can neither change nor delete it. After the browser data
  is cleared the token is lost - the administrator then removes the model (below).
* **Built-in models always take precedence.** A shared model must not have the id of a built-in model or of a model from `models-extra`.
  A setup cannot be published without its components and a component used by a shared setup cannot be removed.
* **A password (optional).** `SIM3D_PUBLISH_PASSWORD` in `.env`: without the password a new model is not published. Updating and removing use the token.
* **nginx.** The default limit of the request body is 1 MB - the example has `client_max_body_size 4m`. `Host` must pass through together with the port
  (`$http_host`), otherwise the server rejects a write from the browser (the origin check).
* **Backup and administration.** It is enough to back up `models-users/` (the files `<category>/<id>.json` and `.meta`). You remove a model by deleting
  both files (the change shows after a page reload). If you want to “promote” it among the administrator's own models, move the `.json` file to
  `models-extra/` (and delete the `.meta`): nobody can then change it through the app.
* The server writes the writes to the log (`docker compose logs sim3d`: “Published model …”, with the IP from `X-Forwarded-For`).

## When something does not work

* **403** - the name in the address is not in `SIM3D_ALLOWED_HOSTS` (`docker compose logs` prints it). After editing `.env`: `docker compose up -d`.
* **No measurements or missing custom models** - the `data/` and `models-extra/` folders must be readable for `SIM3D_UID`
  (`ls -ln data models-extra`). Either set `SIM3D_UID`/`SIM3D_GID` to the owner, or `chmod -R a+rX data models-extra`.
* **nginx in another container or on another machine** - `127.0.0.1` is not enough for it: set `SIM3D_BIND` to the IP of the server,
  or connect both services to a common Docker network and use `http://sim3d:8642` in nginx (the port does not need to be published).
* **The “Publish on server” button is missing or says that publishing is not enabled** - the `models-users` folder is not writable
  for `SIM3D_UID` (see above), or version 0.8.1 or newer has not been deployed to the server yet (`docker compose up -d --build`).
* **Publishing fails with error 413 or 403** - nginx: `client_max_body_size` or `Host $http_host` is missing (see above).
  * **403 with JSON `"error": "origin"`** (89 bytes or more): the `Origin` from the browser does not equal the `Host` the app received (the message and `docker compose logs`
    print both). In the chain nginx → Apache → app, Apache by default sends the backend address to the app (`Host: 127.0.0.1:8642`). The fix in Apache:
    `ProxyPreserveHost On` in the vhost/`<Location>` where the `ProxyPass` to the app is (verify with `ngrep -d lo port 8642` - the original name should be visible).
    If that is not possible, set `SIM3D_TRUST_FORWARDED_HOST=1` in `.env` (+ `docker compose up -d`): the app compares `Origin` with `X-Forwarded-Host`,
    which Apache adds by itself. Turn it on only when the app is reachable exclusively through the proxy.
* The app has no login of its own. For access from the internet use `auth_basic` (in the example), a VPN or another authentication in the proxy.
  Anybody who reaches the app can publish models - with open access set `SIM3D_PUBLISH_PASSWORD`.
