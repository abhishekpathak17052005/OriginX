import base64
import hashlib
import io
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageOps, PngImagePlugin

from app.middleware.media_body_limit import MediaBodyLimitMiddleware
from app.services import media_forensics as media
from tests.conftest import create_test_client


def encoded(image, fmt="PNG", **kwargs):
    out = io.BytesIO()
    image.save(out, format=fmt, **kwargs)
    return out.getvalue()


def input_json(raw, mime=None):
    return {"data":base64.b64encode(raw).decode(), **({"mime":mime} if mime else {})}


def test_fixture_edited_notice_has_close_hash_and_visible_difference():
    r = media.synthetic_media("edited")
    assert r["provenance"] == "synthetic"
    c = r["comparison"]
    assert c["relation"] == "visual_similarity_candidate"
    assert 0 < c["dhash_distance"] <= media.HASH_THRESHOLD
    assert c["difference"]["changed_pixel_percent"] > 0
    assert r["image"]["sha256"] != r["reference"]["sha256"]
    assert r["image"]["jpeg_residual"] is None
    assert "24 hours" in r["demo_ground_truth"]


def test_fixture_normal_recompression_produces_residual_without_false_verdict():
    r = media.synthetic_media("recompressed")
    assert r["comparison"]["relation"] == "visual_similarity_candidate"
    assert r["comparison"]["difference"]["mean_absolute_rgb_difference"] > 0
    assert r["image"]["jpeg_residual"]["mean_absolute_rgb_difference"] > 0
    assert r["image"]["jpeg_residual"]["quality"] == 90
    assert "verdict" not in r and "manipulated" not in r
    assert "no wording was intentionally edited" in r["demo_ground_truth"]


def test_exact_duplicate_and_zero_difference():
    r = media.synthetic_media("identical")
    c = r["comparison"]
    assert c["relation"] == "identical_file" and c["dhash_distance"] == 0
    assert c["difference"]["mean_absolute_rgb_difference"] == 0
    assert c["difference"]["changed_pixel_percent"] == 0
    assert r["image"]["sha256"] == r["reference"]["sha256"]


def test_exact_bytes_and_different_container_with_same_pixels():
    source = media._poster("2")
    a, b = encoded(source, compress_level=0), encoded(source, compress_level=9)
    r = media.analyze_media(a, reference=b)
    assert r["image"]["sha256"] == hashlib.sha256(a).hexdigest()
    assert r["reference"]["sha256"] == hashlib.sha256(b).hexdigest()
    assert r["image"]["sha256"] != r["reference"]["sha256"]
    assert r["comparison"]["relation"] == "identical_decoded_raster"


def test_exif_orientation_normalizes_pixels_and_dimensions():
    source = Image.new("RGB",(70,40),"orange")
    source.paste("blue",(0,0,20,15))
    exif=Image.Exif()
    exif[274]=6
    a=encoded(source,exif=exif)
    b=encoded(source.transpose(Image.Transpose.ROTATE_270))
    r=media.analyze_media(a,reference=b)
    assert (r["image"]["width"],r["image"]["height"]) == (70,40)
    assert (r["image"]["normalized_width"],r["image"]["normalized_height"]) == (40,70)
    assert r["image"]["metadata"]["orientation"]==6
    assert r["comparison"]["relation"]=="identical_decoded_raster"
    assert r["comparison"]["difference"]["changed_pixel_percent"]==0


def test_privacy_allowlisted_metadata_and_stripped_preview():
    exif=Image.Exif()
    exif[36867]="2026:06:12 13:14:15"
    exif[315]="private person"
    exif[305]="secret editor name"
    exif[34853]={1:"N",2:(1.0,2.0,3.0)}
    pnginfo=PngImagePlugin.PngInfo()
    pnginfo.add_text("Secret","private png comment")
    raw=encoded(Image.new("RGB",(30,30),"white"),exif=exif,pnginfo=pnginfo)
    r=media.analyze_media(raw)
    m=r["image"]["metadata"]
    assert m["exif_present"] and m["gps_tag_present"] and m["software_tag_present"]
    assert m["capture_time_as_written"]=="2026-06-12T13:14:15"
    assert m["capture_time_zone_verified"] is False
    assert "private person" not in json.dumps(r)
    assert "secret editor name" not in json.dumps(r)
    preview=base64.b64decode(r["image"]["preview"].split(",")[1])
    with Image.open(io.BytesIO(preview)) as image:
        assert not image.getexif()
        assert not image.info


def test_missing_metadata_and_single_image_no_pair_or_jpeg_map():
    r=media.analyze_media(encoded(Image.new("RGB",(20,20),"white")))
    assert not r["image"]["metadata"]["exif_present"]
    assert r["image"]["metadata"]["capture_time_as_written"] is None
    assert r["reference"] is None and r["comparison"] is None
    assert r["image"]["jpeg_residual"] is None


def test_low_detail_hash_collision_not_candidate():
    a=encoded(Image.new("RGB",(64,64),"red"))
    b=encoded(Image.new("RGB",(64,64),"blue"))
    c=media.analyze_media(a,reference=b)["comparison"]
    assert c["dhash_distance"]==0
    assert c["detail_sufficient"] is False
    assert c["relation"]=="no_near_match_signal"


def test_different_dimensions_no_aligned_difference_even_if_similar():
    source=media._poster("2")
    c=media.analyze_media(encoded(source),reference=encoded(source.resize((360,240))))["comparison"]
    assert c["aspect_compatible"] and not c["same_normalized_dimensions"]
    assert c["difference"] is None


def test_aspect_ratio_gate():
    source=media._poster("2")
    c=media.analyze_media(encoded(source),reference=encoded(source.resize((720,220))))["comparison"]
    assert not c["aspect_compatible"]
    assert c["relation"]=="no_near_match_signal"


def test_alpha_is_part_of_raster_identity():
    a=encoded(Image.new("RGBA",(30,30),(10,30,70,0)))
    b=encoded(Image.new("RGBA",(30,30),(10,30,70,255)))
    r=media.analyze_media(a,reference=b)
    assert r["image"]["raster_sha256"]!=r["reference"]["raster_sha256"]


@pytest.mark.parametrize("fmt,mime", [("PNG","image/png"),("JPEG","image/jpeg"),("WEBP","image/webp")])
def test_accepted_file_formats(fmt,mime):
    r=media.analyze_media(encoded(Image.new("RGB",(15,10),"navy"),fmt),image_mime=mime)
    assert r["image"]["format"]==fmt
    assert r["image"]["mime"]==mime


@pytest.mark.parametrize("value",["","not base64!","data:image/png;base64,aaaa","a==="])
def test_bad_base64(value):
    with pytest.raises(ValueError):
        media.decode_base64(value)


def test_reject_file_mime_mismatch_and_unsupported_types():
    raw=encoded(Image.new("RGB",(20,20),"red"))
    with pytest.raises(ValueError,match="does not match"):
        media.analyze_media(raw,image_mime="image/jpeg")
    with pytest.raises(ValueError):
        media.analyze_media(encoded(Image.new("RGB",(20,20),"red"),"GIF"))
    with pytest.raises(ValueError):
        media.analyze_media(raw[:40])


def test_animation_rejected():
    one=Image.new("RGB",(10,10),"red")
    two=Image.new("RGB",(10,10),"blue")
    raw=encoded(one,"PNG",save_all=True,append_images=[two],duration=100)
    with pytest.raises(ValueError,match="multi-frame"):
        media.analyze_media(raw)


def test_pixel_and_file_limits_before_decode(monkeypatch):
    raw=encoded(Image.new("RGB",(100,100),"red"))
    monkeypatch.setattr(media,"MAX_PIXELS",5000)
    with pytest.raises(ValueError,match="megapixel"):
        media.analyze_media(raw)
    monkeypatch.setattr(media,"MAX_IMAGE_BYTES",10)
    with pytest.raises(ValueError,match="6 MiB"):
        media.analyze_media(raw)


def test_preview_bounded_and_map_contains_real_png():
    raw=encoded(Image.new("RGB",(1000,800),"red"))
    r=media.analyze_media(raw,reference=raw)
    for data in [r["image"]["preview"],r["comparison"]["difference"]["heatmap"]]:
        with Image.open(io.BytesIO(base64.b64decode(data.split(",")[1]))) as image:
            assert max(image.size)==media.PREVIEW_SIDE
            assert image.format=="PNG"


def test_api_modes_and_no_external_requests(monkeypatch):
    def fail(*_,**__): pytest.fail("Media forensics called an external provider")
    monkeypatch.setattr("requests.sessions.Session.request",fail)
    client=create_test_client()
    for scenario in ("edited","recompressed","identical"):
        r=client.post("/analysis/media-forensics",json={"mode":"synthetic","scenario":scenario})
        assert r.status_code==200 and r.json()["scenario"]==scenario
    data=input_json(encoded(Image.new("RGB",(30,30),"green")),"image/png")
    r=client.post("/analysis/media-forensics",json={"mode":"submitted","image":data})
    assert r.status_code==200 and r.json()["provenance"]=="submitted"
    assert client.post("/analysis/media-forensics",json={"mode":"synthetic","image":data}).status_code==422
    assert client.post("/analysis/media-forensics",json={"mode":"submitted","scenario":"edited","image":data}).status_code==422
    assert client.post("/analysis/media-forensics",json={"mode":"submitted","reference":data}).status_code==422


def test_api_does_not_echo_invalid_upload_value():
    value="PRIVATE-UPLOADED-DATA"
    r=create_test_client().post("/analysis/media-forensics",json={"mode":"submitted","image":{"data":value,"mime":"image/gif"}})
    assert r.status_code==422
    assert value not in r.text
    assert "input" not in r.json()["detail"][0]


def test_body_limit_rejects_declared_and_streamed_body():
    app=FastAPI()
    app.add_middleware(MediaBodyLimitMiddleware,max_bytes=20)
    @app.post("/analysis/media-forensics")
    async def target():
        return {"ok":True}
    @app.post("/elsewhere")
    async def elsewhere():
        return {"ok":True}
    client=TestClient(app)
    assert client.post("/analysis/media-forensics",content=b"x"*21).status_code==413
    assert client.post("/analysis/media-forensics",content=iter([b"x"*12,b"x"*12])).status_code==413
    assert client.post("/analysis/media-forensics",content=b"x"*20).status_code==200
    assert client.post("/elsewhere",content=b"x"*21).status_code==200


def test_api_rate_and_concurrency_limits():
    from app.middleware.rate_limit import _rules
    from app.routes import analysis
    assert any(r.path=="/analysis/media-forensics" for r in _rules())
    assert analysis._media_slots.acquire(blocking=False)
    assert analysis._media_slots.acquire(blocking=False)
    try:
        r=create_test_client().post("/analysis/media-forensics",json={"mode":"synthetic"})
        assert r.status_code==503
    finally:
        analysis._media_slots.release()
        analysis._media_slots.release()
