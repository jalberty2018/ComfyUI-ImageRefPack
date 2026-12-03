"""Raw request streaming avoids multipart helpers that spool uploads to disk."""
import asyncio
import io
import logging

from aiohttp import web
from PIL import Image, UnidentifiedImageError

from . import media
from .encrypted_store import MAX_BYTES, get_store
from .refs import _crop
from .routes import _rotation

HEADERS = {"Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff"}


async def upload(request):
    data = bytearray()
    async for chunk in request.content.iter_chunked(64 * 1024):
        data.extend(chunk)
        if len(data) > MAX_BYTES:
            raise web.HTTPRequestEntityTooLarge(max_size=MAX_BYTES, actual_size=len(data))
    try:
        with Image.open(io.BytesIO(data)) as image:
            mime = Image.MIME.get(image.format, "application/octet-stream")
            image.verify()
        name = get_store().put(bytes(data), mime)
    except (ValueError, OSError, UnidentifiedImageError) as error:
        raise web.HTTPBadRequest(text=str(error)) from error
    return web.json_response({"name": name}, headers=HEADERS)


async def view(request):
    try:
        data, mime = get_store().read(request.query.get("file", ""))
        if request.query.get("thumb") == "1":
            crop = _crop([float(v) for v in request.query["crop"].split(",")]) if "crop" in request.query else None
            data = media.thumbnail_png(io.BytesIO(data), crop=crop,
                                       rotation=_rotation(request.query.get("rotate")),
                                       mirror=request.query.get("mirror") == "1")
            mime = "image/png"
        return web.Response(body=data, content_type=mime, headers=HEADERS)
    except (ValueError, OSError) as error:
        raise web.HTTPNotFound(text=str(error), headers=HEADERS) from error


async def acknowledge(request):
    try:
        get_store().delete(request.query.get("file", ""), output_only=True)
    except (ValueError, OSError) as error:
        raise web.HTTPBadRequest(text=str(error)) from error
    return web.json_response({"deleted": True}, headers=HEADERS)


async def cleanup_context(app):
    async def clean():
        while True:
            await asyncio.sleep(60)
            try:
                # Do not create a store until the first encrypted upload/save.
                from . import encrypted_store
                if encrypted_store._store is not None:
                    encrypted_store._store.expire()
            except OSError:
                logging.getLogger(__name__).exception("Encrypted output cleanup failed")
    task = asyncio.create_task(clean())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    from . import encrypted_store
    if encrypted_store._store is not None:
        encrypted_store._store.close()


try:
    from server import PromptServer
except ImportError:
    pass
else:
    PromptServer.instance.routes.post("/image_refpack/encrypted/upload")(upload)
    PromptServer.instance.routes.get("/image_refpack/encrypted/view")(view)
    PromptServer.instance.routes.post("/image_refpack/encrypted/ack")(acknowledge)
    PromptServer.instance.app.cleanup_ctx.append(cleanup_context)
