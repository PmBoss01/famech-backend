# Re-exported from setup.validators (the shared cross-app location) so
# existing migrations that reference this module's dotted path keep working.
from setup.validators import MAX_AUDIO_SIZE_BYTES, MAX_IMAGE_SIZE_BYTES, validate_audio_size, validate_image_size

__all__ = ["MAX_AUDIO_SIZE_BYTES", "MAX_IMAGE_SIZE_BYTES", "validate_audio_size", "validate_image_size"]
