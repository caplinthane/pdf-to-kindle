# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Cover thumbnail helpers for AZW3 export."""

from io import BytesIO

from .azw3_errors import Azw3ExportError


def _cover_thumbnail(image_data):
    try:
        from PIL import Image, ImageOps

        with Image.open(BytesIO(image_data)) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((300, 480), Image.Resampling.LANCZOS)
            thumbnail = BytesIO()
            image.save(thumbnail, format="JPEG", quality=88, optimize=True)
            return thumbnail.getvalue()
    except ImportError:
        return image_data
    except Exception as error:
        raise Azw3ExportError(
            f"Could not create the cover thumbnail: {error}"
        ) from error


def _image_resource_layout(images):
    cover_position = next(
        (index for index, (_, _, is_cover, _) in enumerate(images) if is_cover),
        None,
    )
    resources = []
    image_numbers = {}
    thumbnail_index = None

    for index, (href, image_data, _, media_type) in enumerate(images):
        resource_number = len(resources) + 1
        resources.append(image_data)
        image_numbers[href] = (resource_number, media_type)
        if index == cover_position:
            thumbnail_index = len(resources)
            resources.append(_cover_thumbnail(image_data))

    return resources, image_numbers, cover_position, thumbnail_index
