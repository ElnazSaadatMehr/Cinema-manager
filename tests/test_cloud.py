"""Deployment checks without external network access."""
import io

import pytest

import media_storage
from postgres_backend import connection_options


def test_pooler_requires_encryption():
    url = 'postgresql://cinema_app.project@pool.example.org:5432/postgres'
    assert connection_options(url+'?sslmode=disable')['sslmode']=='require'
    assert connection_options(url+'?sslmode=verify-full')['sslmode']=='verify-full'


def test_cloud_media_is_persistent_and_key_stays_private(monkeypatch, app_module):
    from PIL import Image
    from management import image_url
    monkeypatch.setenv('SUPABASE_URL','https://example.supabase.co')
    monkeypatch.setenv('SUPABASE_STORAGE_KEY','sb_secret_example')
    monkeypatch.setenv('SUPABASE_BUCKET','cinema-media')
    calls=[]

    def upload(request, timeout):
        calls.append(request)
        return io.BytesIO(b'{}')

    monkeypatch.setattr(media_storage, 'urlopen', upload)
    picture=io.BytesIO()
    Image.new('RGBA',(2000,100)).save(picture,'PNG')
    picture.seek(0)
    with app_module.app.test_request_context(method='POST',data={'PosterURL':(picture,'test.png')}):
        url=image_url('PosterURL')
    assert url.startswith('https://example.supabase.co/storage/v1/object/public/cinema-media/')
    assert 'sb_secret' not in url
    request,=calls
    assert request.full_url==url.replace('/public/','/')
    assert request.headers['Apikey']=='sb_secret_example'
    with Image.open(io.BytesIO(request.data)) as im:
        assert im.format=='JPEG' and im.width==1800
    monkeypatch.delenv('SUPABASE_STORAGE_KEY')
    with pytest.raises(media_storage.StorageError):
        media_storage.upload_jpeg('test.jpg',b'')
