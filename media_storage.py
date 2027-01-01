"""Backend-only upload to a public Supabase Storage bucket."""
import os
import re
from urllib.error import URLError
from urllib.request import Request, urlopen


class StorageError(Exception):
    pass


def upload_jpeg(name, data):
    base = os.getenv('SUPABASE_URL', '').rstrip('/')
    key = os.getenv('SUPABASE_STORAGE_KEY', '')
    bucket = os.getenv('SUPABASE_BUCKET', 'cinema-media')
    if not (re.fullmatch(r'https://[a-z0-9-]+\.supabase\.co', base)
            and re.fullmatch(r'[\w-]+', bucket) and re.fullmatch(r'[\w-]+\.jpg', name)
            and key):
        raise StorageError('Check Supabase URL, storage key, bucket and image name')
    headers = {'apikey': key, 'Content-Type': 'image/jpeg', 'Cache-Control': '31536000'}
    if not key.startswith('sb_secret_'):
        headers['Authorization'] = 'Bearer ' + key
    path = f'{bucket}/{name}'
    req = Request(base+'/storage/v1/object/'+path, data=data, headers=headers, method='POST')
    try:
        with urlopen(req, timeout=15) as response:
            response.read()
    except URLError as exc:
        raise StorageError('Supabase Storage upload failed') from exc
    return base+'/storage/v1/object/public/'+path
