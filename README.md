# iSponsorBlockTV web device manager

A small web page for adding, renaming and removing iSponsorBlockTV devices without running the setup wizard.
It runs on the same image as iSponsorBlockTV and uses its built-in pairing code.

## Files

- `docker-compose.yml`: iSponsorBlockTV plus the web page
- `web.py`: the web page

## New install

```bash
mkdir isponsorblocktv && cd isponsorblocktv
# copy docker-compose.yml and web.py here
mkdir data
docker run --rm -it -v ./data:/app/data ghcr.io/dmunozv04/isponsorblocktv --setup   # first-time config
docker compose up -d
```

Open `http://<server-ip>:8098`.

## Already running iSponsorBlockTV

Use only the `isponsorblocktv-web` service and change two things to match your setup:

- `./data:/app/data`: point it at the same folder your iSponsorBlockTV container uses (the one that holds `config.json`)
- `TARGET_CONTAINER`: your iSponsorBlockTV container's name (`docker ps` shows it)

In Portainer, put `web.py` somewhere on the host and use the full path in the volume line, e.g.
`/opt/isponsorblocktv-web/web.py:/web/web.py:ro`.

## Adding a TV

On the TV: YouTube app → Settings → Link with TV code. Enter that code on the page.
After any change the page restarts the iSponsorBlockTV container so it picks up the new device.

## Notes

- There is no login. Keep port 8098 on your LAN only; do not port-forward it.
- It mounts the Docker socket only to restart the iSponsorBlockTV container.
