import mimetypes
import re
from pathlib import Path

from django.contrib.staticfiles import finders
from django.http import FileResponse, Http404, HttpResponse, StreamingHttpResponse

SINGLE_RANGE = re.compile(r"bytes=([0-9]{0,19})-([0-9]{0,19})")
VIDEO_TYPES = {"video/mp4", "video/webm", "video/ogg"}
CHUNK_SIZE = 64 * 1024


def video_response(request, source):
    if source.video:
        name = source.video.name
        try:
            size = source.video.size
        except OSError as error:
            raise Http404("Видео не найдено.") from error
        open_file = source.video.open
    elif source.video_asset and (filename := finders.find(source.video_asset)):
        path = Path(filename)
        name, size, open_file = path.name, path.stat().st_size, path.open
    else:
        raise Http404("Видео не найдено.")

    content_type = mimetypes.guess_type(name)[0]
    if content_type not in VIDEO_TYPES or not size:
        raise Http404("Видео недоступно.")

    range_header = request.headers.get("Range", "")
    match = None if request.headers.get("If-Range") else SINGLE_RANGE.fullmatch(range_header)
    if match and any(match.groups()):
        start, end = match.groups()
        if start:
            first = int(start)
            last = min(int(end), size - 1) if end else size - 1
        else:
            first = max(0, size - int(end))
            last = size - 1
        if first > last:
            return HttpResponse(status=416, headers={
                "Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes",
            })
        length = last - first + 1
        headers = {
            "Content-Range": f"bytes {first}-{last}/{size}",
            "Content-Length": str(length),
            "Accept-Ranges": "bytes",
        }
        if request.method == "HEAD":
            return HttpResponse(status=206, content_type=content_type, headers=headers)
        return StreamingHttpResponse(
            file_slice(open_file, first, length), status=206, content_type=content_type, headers=headers,
        )

    headers = {"Content-Length": str(size), "Accept-Ranges": "bytes"}
    if request.method == "HEAD":
        return HttpResponse(content_type=content_type, headers=headers)
    try:
        return FileResponse(open_file("rb"), content_type=content_type, headers=headers)
    except OSError as error:
        raise Http404("Видео не найдено.") from error


def file_slice(open_file, start, length):
    with open_file("rb") as video:
        video.seek(start)
        remaining = length
        while remaining:
            data = video.read(min(remaining, CHUNK_SIZE))
            if not data:
                break
            remaining -= len(data)
            yield data
