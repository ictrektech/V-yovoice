"""同域浏览器代理；兼容推理接口仍由 vvoice.main 提供。"""
from __future__ import annotations

import httpx
from fastapi import Request, HTTPException
from fastapi.responses import Response, StreamingResponse
from starlette.background import BackgroundTask


async def _limited_body(request: Request, limit: int):
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise HTTPException(413, "request too large")
        yield chunk


async def proxy(request: Request, path: str) -> Response:
    # 只有录音上传使用大文件额度，普通 RPC 保持原来的限制。
    upload = request.method == "POST" and path == "studio-api/transcript-media"
    limit = (500 if upload else 28) << 20
    length = request.headers.get("content-length")
    if length and length.isdecimal() and int(length) > limit:
        raise HTTPException(413, "request too large")
    chunks = _limited_body(request, limit)
    content = chunks if upload else b"".join([part async for part in chunks])
    headers = {key: value for key, value in request.headers.items() if key.lower() in {"authorization", "content-type", "range", "if-none-match"}}
    client = httpx.AsyncClient(timeout=150)
    response = None
    streaming = False

    async def close():
        if response is not None:
            await response.aclose()
        await client.aclose()

    try:
        upstream = client.build_request(request.method, f"http://127.0.0.1:7080/{path}", params=request.query_params, content=content, headers=headers)
        response = await client.send(upstream, stream=True)
        excluded = {"transfer-encoding", "connection", "content-encoding", "content-length"}
        forwarded = {key: value for key, value in response.headers.items() if key.lower() not in excluded}
        if path.startswith("studio-api/media/") and request.method == "GET":
            if "content-length" in response.headers and "content-encoding" not in response.headers:
                forwarded["content-length"] = response.headers["content-length"]
            result = StreamingResponse(response.aiter_bytes(), status_code=response.status_code,
                                       headers=forwarded, background=BackgroundTask(close))
            streaming = True
            return result
        return Response(await response.aread(), status_code=response.status_code, headers=forwarded)
    except httpx.HTTPError:
        raise HTTPException(503, "Voice workbench is unavailable") from None
    finally:
        if not streaming:
            await close()
