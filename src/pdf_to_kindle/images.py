"""Convert extracted PDF images into formats that EPUB readers support."""

import pymupdf

SUPPORTED_FORMATS = {"jpeg", "png"}


def _normalise_format(image_format):
    image_format = (image_format or "").lower()
    return "jpeg" if image_format in {"jpg", "jpeg"} else image_format


def _to_supported_colorspace(pixmap):
    """Return a pixmap that can be encoded as PNG."""
    colorspace = pixmap.colorspace
    if colorspace is not None and colorspace in (
        pymupdf.csRGB,
        pymupdf.csGRAY,
    ):
        return pixmap
    try:
        return pymupdf.Pixmap(pymupdf.csRGB, pixmap)
    except Exception as error:
        raise ValueError(f"unsupported image colorspace: {error}") from error


def prepare_image(image_data, mask_data=None, image_format=""):
    """Return ``(data, format, warnings)`` for one EPUB image.

    JPEG images without a mask pass through unchanged. Other images are
    converted to PNG. A mask that does not match the image size is ignored
    instead of dropping the whole image.
    """
    image_format = _normalise_format(image_format)
    warnings = []

    if image_format == "jpeg" and not mask_data:
        return image_data, "jpeg", warnings

    try:
        pixmap = pymupdf.Pixmap(image_data)
    except Exception as error:
        raise ValueError(f"image data cannot be read: {error}") from error

    if mask_data:
        try:
            mask = pymupdf.Pixmap(mask_data)
        except Exception as error:
            warnings.append(f"image mask cannot be read: {error}")
        else:
            if (
                mask.width != pixmap.width
                or mask.height != pixmap.height
                or mask.n != 1
            ):
                warnings.append(
                    "image mask size does not match the image; mask ignored"
                )
            else:
                try:
                    pixmap = pymupdf.Pixmap(pixmap, mask)
                except Exception as error:
                    warnings.append(f"image mask cannot be applied: {error}")

    pixmap = _to_supported_colorspace(pixmap)
    try:
        return pixmap.tobytes("png"), "png", warnings
    except Exception as error:
        raise ValueError(f"image cannot be encoded as PNG: {error}") from error
