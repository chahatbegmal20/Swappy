from apps.api.services.media_types import media_kind, whisper_filename


def test_mp4_without_mime_is_video():
    assert media_kind("trailer.mp4", "") == "video"
    assert media_kind("movie.MP4", "application/octet-stream") == "video"


def test_audio_image_and_pdf():
    assert media_kind("voice.m4a", "") == "audio"
    assert media_kind("poster.jpg", "image/jpeg") == "image"
    assert media_kind("script.pdf", "application/pdf") == "document"


def test_whisper_name_defaults_for_a_blank_video_name():
    assert whisper_filename("clip.webm", "video") == "clip.webm"
    assert whisper_filename("take", "video") == "clip.mp4"
