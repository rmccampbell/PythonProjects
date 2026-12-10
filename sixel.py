#!/usr/bin/env python3
import re
import numpy as np
from numpy.typing import NDArray
from PIL import Image
from PIL.Image import Dither, Palette

type Array2D[ST: np.generic] = np.ndarray[tuple[int, int], np.dtype[ST]]
type ImageType = NDArray[np.uint8] | Image.Image


def _resolve_size(img: Image.Image, width: int | None, height: int | None):
    if width is not None and height is not None:
        return width, height
    elif width is not None:
        return width, round(img.height * width / img.width)
    elif height is not None:
        return round(img.width * height / img.height), height
    else:
        return img.size


def get_palette(img: Image.Image, mode='RGB') -> Array2D[np.uint8]:
    assert img.palette is not None
    mode = mode or img.palette.mode
    return np.array(img.getpalette(mode), dtype=np.uint8).reshape(-1, len(mode))


def convert_and_quantize(
    img: ImageType, width: int | None = None, height: int | None = None,
    ncolors=256, dither=True
) -> tuple[Array2D[np.uint8], Array2D[np.uint8]]:
    if isinstance(img, np.ndarray):
        img = Image.fromarray(img)
    size = _resolve_size(img, width, height)
    if img.mode == 'P' and img.size == size:
        palette = get_palette(img)
        if len(palette) <= ncolors:
            return np.array(img), palette
    if img.mode != 'RGB':
        img = img.convert('RGB')
    if img.size != size:
        img = img.resize(size)
    dither_mode = Dither.FLOYDSTEINBERG if dither else Dither.NONE
    palette_mode = Palette.WEB if dither else Palette.ADAPTIVE
    palette_img = img.convert(
        'P', dither=dither_mode, palette=palette_mode, colors=ncolors)
    return np.array(palette_img), get_palette(palette_img)


def image_to_sixel(
        img: ImageType, width: int | None = None, height: int | None = None,
        ncolors=256, dither=True) -> str:
    newimg, palette = convert_and_quantize(img, width, height, ncolors, dither)
    height, width = newimg.shape
    # Convert palette values to 0-100 range
    palette = np.round(palette * (100 / 255)).astype(np.uint8)
    # Sixel header and raster attributes:
    # "<pixel aspect height>;<pixel aspect width>;<image width>;<image height>
    buff = [f'\x1bPq"1;1;{width};{height}']
    # Setup color map
    for i, color in enumerate(palette):
        buff.append(f'#{i};2;{color[0]};{color[1]};{color[2]}')
    # Divide image into strips of 6 rows
    for y in range(0, height, 6):
        strip = newimg[y:y+6].astype(np.int32)
        # Do at most 6 passes per strip
        for _ in range(6):
            # Pick arbitrary unmarked color for each column, draw all pixels of
            # those colors in those columns, and mark those pixels as done
            colors = strip.max(axis=0)
            masks = (strip == colors) & (colors != -1)
            # Convert to little-endian bits
            bitmasks = np.packbits(masks, axis=0, bitorder='little').ravel()
            strip[masks] = -1

            lastcolor = -1
            for color, bitmask in zip(colors.tolist(), bitmasks.tolist()):
                # Change color only if different from the last color
                if color != -1:
                    if color != lastcolor:
                        buff.append(f'#{color}')
                    lastcolor = color
                # Convert to sixel character
                buff.append(chr(bitmask + 0x3f))

            if np.all(strip == -1):
                break
            # Return to start of line
            buff.append('$')
        # Next line
        buff.append('-')
    # String terminator
    buff.append('\x1b\\')
    s = ''.join(buff)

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
