import re
from typing import cast
import numpy as np
from numpy.typing import NDArray
import numpy.ma as ma
from PIL import Image
from PIL.Image import Dither, Palette


U8 = np.uint8
type Array2D[ST: np.generic] = np.ndarray[tuple[int, int], np.dtype[ST]]
type Array3D[ST: np.generic] = np.ndarray[tuple[int, int, int], np.dtype[ST]]
type Masked2D[ST: np.generic] = ma.MaskedArray[tuple[int, int], np.dtype[ST]]
type Masked3D[ST: np.generic] = ma.MaskedArray[tuple[int, int, int], np.dtype[ST]]
type ImageType = NDArray[U8] | Image.Image


def _resolve_size(img: Image.Image, width: int | None, height: int | None):
    if width is not None and height is not None:
        return width, height
    elif width is not None:
        return width, round(img.height * width / img.width)
    elif height is not None:
        return round(img.width * height / img.height), height
    else:
        return img.width, img.height


def get_palette(img: Image.Image) -> Array2D[U8]:
    return np.array(img.getpalette(), dtype=U8).reshape(-1, 3)


def convert_and_quantize(
    img: ImageType, width: int | None = None, height: int | None = None,
    ncolors=256, dither=True
) -> tuple[Array2D[U8], Array2D[U8]]:
    if isinstance(img, np.ndarray):
        img = Image.fromarray(img)
    size = _resolve_size(img, width, height)
    if img.mode != 'P' or ncolors != 256 or img.size != size:
        img = img.convert('RGB').resize(size)
        dither_mode = Dither.FLOYDSTEINBERG if dither else Dither.NONE
        palette_mode = Palette.WEB if dither else Palette.ADAPTIVE
        img = img.convert(
            'P', dither=dither_mode, palette=palette_mode, colors=ncolors)
    return np.array(img), get_palette(img)


def image_to_sixel(
    img: ImageType, width: int | None = None, height: int | None = None,
    ncolors=256, dither=True
) -> str:
    newimg, palette = convert_and_quantize(img, width, height, ncolors, dither)
    height, width = newimg.shape
    # Convert palette values to 0-100 range
    palette = np.round(palette * (100 / 255)).astype(U8)
    # Sixel header and raster attributes:
    # "<pixel aspect height>;<pixel aspect width>;<image width>;<image height>
    buff = [f'\x1bPq"1;1;{width};{height}']
    # Setup color map
    for i, color in enumerate(palette):
        buff.append(f'#{i};2;{color[0]};{color[1]};{color[2]}')

    masked_img = ma.array(np.pad(newimg, ((0, -height % 6), (0, 0))))
    masked_img[height:] = ma.masked
    # Divide image into strips of 6 rows
    sixel_strips = masked_img.reshape(-1, 6, width)

    sixel_data_blocks = []
    for _ in range(6):
        # Pick arbitrary unmarked color for each sixel cell, draw all pixels of
        # those colors in those cells, and mark those pixels as done
        colors_3d = sixel_strips.min(axis=1, keepdims=True)
        colors = colors_3d[:, 0]
        empty_rows = np.all(colors.mask, axis=1)
        if np.all(empty_rows):
            break
        masks = (sixel_strips == colors_3d).data & ~colors_3d.mask
        sixel_strips[masks] = ma.masked
        # Convert to little-endian bits
        bitmasks = np.packbits(masks, axis=1, bitorder='little')[:, 0]
        sixel_chars = (bitmasks + 0x3f).view('S1')
        color_diff = (colors[:, :-1] != colors[:, 1:]).data
        color_change = ~colors.mask & np.insert(color_diff, 0, True, axis=1)
        color_strs = np.where(color_change, b'#' + colors.astype(bytes), b'')
        sixel_data_rows = (np.dstack((color_strs, sixel_chars))
                           .reshape(sixel_strips.shape[0], -1))
        sixel_data_rows[empty_rows] = b''
        sixel_data_blocks.append(sixel_data_rows)

    sixel_data = np.concatenate(sixel_data_blocks, axis=1)

    # Replace repeated characters with run-length encoding
    s = re.sub(r'([?-~])\1{3,}', lambda m: f'!{len(m.group())}{m.group(1)}', s)
    return s


if __name__ == '__main__':
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument('image')
    p.add_argument('-W', '--width', type=int)
    p.add_argument('-H', '--height', type=int)
    p.add_argument('-n', '--ncolors', type=int, default=256)
    p.add_argument('-d', '--dither', action='store_true', default=True)
    p.add_argument('-D', '--no-dither', action='store_false', dest='dither')
    args = p.parse_args()
    print(image_to_sixel(
        Image.open(args.image), width=args.width, height=args.height,
        ncolors=args.ncolors, dither=args.dither))
