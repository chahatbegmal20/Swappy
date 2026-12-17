"""Image and video requests stay short. Word requests still go to the model."""
from apps.api.services.agent_service import wants_generated_media


def test_a_request_for_a_video_or_image_file_is_not_a_script():
    assert wants_generated_media("give me a content created video")
    assert wants_generated_media("create an image of the poster")
    assert wants_generated_media("create a lighter coloured version of this", "SwappyStudio_Poster.png")


def test_a_request_for_words_still_goes_to_the_model():
    assert not wants_generated_media("write 5 hooks for this project")
    assert not wants_generated_media("draft a caption about the launch")
    assert not wants_generated_media("what should I change in this upload", "notes.mp4")
