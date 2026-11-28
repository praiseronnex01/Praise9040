from io import BytesIO


def upload(client, files):
    payload = []
    for name, content, mime_type in files:
        payload.append((BytesIO(content), name, mime_type))
    return client.post(
        "/upload",
        data={"files": payload},
        headers={"X-Requested-With": "XMLHttpRequest"},
        content_type="multipart/form-data",
    )
