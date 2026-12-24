"""Pictures of the demo items: flat drawings, described completely by a nine-digit code.

The code travels through the app as the image name, so it must survive every shop's URL format
(Footshop's, for example, spells the name digit by digit): kind (2), color (2), view (1),
item number (4).
"""

import colorsys
import re

COLORS: tuple[tuple[str, str], ...] = (
    ("black", "#2b2b2e"),
    ("graphite", "#5b6068"),
    ("sand", "#cdb898"),
    ("ecru", "#e4dccb"),
    ("navy", "#2f3e5c"),
    ("sky blue", "#8fb3cf"),
    ("forest green", "#3f5d4c"),
    ("olive", "#7c7d52"),
    ("burgundy", "#7a2f3b"),
    ("terracotta", "#bd6a4a"),
    ("mustard", "#d0a23f"),
    ("dusty pink", "#d6a3a5"),
    ("lilac", "#a99bc4"),
)
VIEWS = 3
IMAGE_CODE = re.compile(r"(?<!\d)\d{9}(?!\d)")

_SLEEVED = (
    "M148 168 L100 190 Q82 202 74 258 L54 424 Q73 436 95 432 L122 300 L122 452 "
    "Q200 462 278 452 L278 300 L305 432 Q327 436 346 424 L326 258 Q318 202 300 190 L252 168 "
    "Q200 206 148 168 Z"
)
_LEGS = (
    "M138 120 L262 120 Q276 210 280 300 L286 488 Q258 496 230 490 L203 250 L197 250 L170 490 "
    "Q142 496 114 488 L120 300 Q124 210 138 120 Z"
)

# {c}: the item's color, {d}: a darker shade for seams, {l}: a lighter one.
_SHAPES: dict[str, str] = {
    "tshirt": (
        '<path d="M148 172 L98 196 L58 284 L112 310 L124 280 L124 446 Q200 456 276 446 '
        'L276 280 L288 310 L342 284 L302 196 L252 172 Q200 216 148 172 Z" fill="{c}"/>'
        '<path d="M148 172 Q200 216 252 172 L244 169 Q200 204 156 169 Z" fill="{d}"/>'
        '<path d="M126 434 Q200 444 274 434" class="seam"/>'
    ),
    "shirt": (
        f'<path d="{_SLEEVED}" fill="{{c}}"/>'
        '<path d="M150 168 L172 152 L200 184 L176 214 Z M250 168 L228 152 L200 184 L224 214 Z" '
        'fill="{l}" stroke="{d}" stroke-width="2"/>'
        '<path d="M200 186 V456 M64 398 L98 406 M336 398 L302 406" class="seam"/>'
        '<path d="M222 248 H258 V286 L240 296 L222 286 Z" class="seam"/>'
        '<g fill="{d}"><circle cx="207" cy="236" r="3.4"/><circle cx="207" cy="284" r="3.4"/>'
        '<circle cx="207" cy="332" r="3.4"/><circle cx="207" cy="380" r="3.4"/>'
        '<circle cx="207" cy="428" r="3.4"/></g>'
    ),
    "sweater": (
        f'<path d="{_SLEEVED}" fill="{{c}}"/>'
        '<path d="M148 168 Q200 206 252 168 L244 160 Q200 190 156 160 Z" fill="{d}"/>'
        '<path d="M122 430 Q200 440 278 430 L278 452 Q200 462 122 452 Z M57 400 L99 410 L95 432 '
        'Q73 436 54 424 Z M343 400 L301 410 L305 432 Q327 436 346 424 Z" fill="{d}"/>'
        '<path d="M160 214 V428 M180 222 V431 M200 224 V432 M220 222 V431 M240 214 V428" '
        'class="seam"/>'
    ),
    "hoodie": (
        '<path d="M150 176 Q142 112 200 106 Q258 112 250 176 Q200 220 150 176 Z" fill="{d}"/>'
        f'<path d="{_SLEEVED}" fill="{{c}}"/>'
        '<path d="M148 168 Q160 126 200 122 Q240 126 252 168 Q226 214 200 220 Q174 214 148 168 Z" '
        'fill="{c}" stroke="{d}" stroke-width="2.5"/>'
        '<path d="M168 166 Q200 134 232 166 Q216 196 200 202 Q184 196 168 166 Z" fill="{d}"/>'
        '<path d="M186 208 V262 M214 208 V258" stroke="{l}" stroke-width="4" '
        'stroke-linecap="round"/>'
        '<path d="M154 344 H246 L264 410 H136 Z M122 432 Q200 442 278 432" class="seam"/>'
    ),
    "jacket": (
        f'<path d="{_SLEEVED}" fill="{{c}}"/>'
        '<path d="M148 168 Q156 144 200 142 Q244 144 252 168 Q226 192 200 194 Q174 192 148 168 Z" '
        'fill="{d}"/>'
        '<path d="M122 424 Q200 434 278 424 L278 452 Q200 462 122 452 Z M56 404 L99 414 L95 432 '
        'Q73 436 54 424 Z M344 404 L301 414 L305 432 Q327 436 346 424 Z" fill="{d}"/>'
        '<path d="M200 192 V456" stroke="{l}" stroke-width="5" stroke-dasharray="5 3"/>'
        '<path d="M142 350 L172 326 M258 350 L228 326 M126 236 Q160 250 196 246 '
        'M274 236 Q240 250 204 246" class="seam"/>'
    ),
    "coat": (
        '<path d="M150 116 L102 140 Q84 154 78 208 L58 396 Q78 408 100 402 L124 254 L108 512 '
        "Q200 528 292 512 L276 254 L300 402 Q322 408 342 396 L322 208 Q316 154 298 140 "
        'L250 116 Q200 140 150 116 Z" fill="{c}"/>'
        '<path d="M150 116 L168 104 L202 226 L162 246 L142 176 Z M250 116 L232 104 L202 226 '
        'L242 246 L258 176 Z" fill="{d}"/>'
        '<path d="M202 226 L196 520 M126 384 H168 V396 H126 M274 384 H236 V396 H274" '
        'class="seam"/>'
        '<g fill="{l}"><circle cx="182" cy="278" r="6"/><circle cx="222" cy="278" r="6"/>'
        '<circle cx="182" cy="330" r="6"/><circle cx="222" cy="330" r="6"/></g>'
    ),
    "vest": (
        '<path d="M150 160 L120 176 Q138 232 114 280 L116 446 Q200 458 284 446 L286 280 '
        'Q262 232 280 176 L250 160 Q200 184 150 160 Z" fill="{c}"/>'
        '<path d="M150 160 Q156 134 200 132 Q244 134 250 160 Q200 184 150 160 Z" fill="{d}"/>'
        '<path d="M126 222 Q200 234 274 222 M118 270 Q200 284 282 270 M115 316 Q200 330 285 316 '
        'M115 362 Q200 376 285 362 M116 408 Q200 422 284 408" class="seam"/>'
        '<path d="M200 178 V454" stroke="{l}" stroke-width="5" stroke-dasharray="5 3"/>'
    ),
    "dress": (
        '<path d="M156 112 L140 118 Q150 176 138 214 Q152 250 156 276 Q118 396 96 500 '
        "Q200 526 304 500 Q282 396 244 276 Q248 250 262 214 Q250 176 260 118 L244 112 "
        'Q200 184 156 112 Z" fill="{c}"/>'
        '<path d="M155 270 Q200 280 245 270 L247 288 Q200 298 153 288 Z" fill="{d}"/>'
        '<path d="M172 300 Q152 410 146 508 M200 302 V514 M228 300 Q248 410 254 508" '
        'class="seam"/>'
    ),
    "skirt": (
        '<path d="M142 180 H258 Q286 300 308 434 Q200 460 92 434 Q114 300 142 180 Z" '
        'fill="{c}"/>'
        '<path d="M142 180 H258 L262 202 Q200 210 138 202 Z" fill="{d}"/>'
        '<path d="M160 208 L134 442 M184 210 L176 448 M216 210 L224 448 M240 208 L266 442" '
        'class="seam"/>'
    ),
    "trousers": (
        f'<path d="{_LEGS}" fill="{{c}}"/>'
        '<path d="M138 120 H262 L264 138 Q200 144 136 138 Z" fill="{d}"/>'
        '<path d="M200 142 V250 M158 150 L146 480 M242 150 L254 480 M136 152 L128 196 '
        'M264 152 L272 196" class="seam"/>'
    ),
    "jeans": (
        f'<path d="{_LEGS}" fill="{{c}}"/>'
        '<path d="M138 120 H262 L265 140 Q200 146 135 140 Z" fill="{d}"/>'
        '<path d="M200 144 V248 M134 146 Q144 184 170 188 L176 146 M266 146 Q256 184 230 188 '
        'L224 146 M200 200 Q214 196 216 146 M116 472 Q142 480 172 474 M284 472 Q258 480 228 474" '
        'stroke="{l}" stroke-width="2.5" stroke-dasharray="6 3" fill="none"/>'
        '<circle cx="200" cy="131" r="5" fill="{l}"/>'
    ),
    "shorts": (
        '<path d="M130 196 H270 Q286 270 298 372 Q254 384 212 376 L202 296 L198 296 L188 376 '
        'Q146 384 102 372 Q114 270 130 196 Z" fill="{c}"/>'
        '<path d="M130 196 H270 L273 218 Q200 226 127 218 Z" fill="{d}"/>'
        '<path d="M200 224 V296 M126 228 L116 268 M274 228 L284 268 M104 358 Q146 370 190 362 '
        'M296 358 Q254 370 210 362" class="seam"/>'
        '<path d="M192 214 V252 M208 214 V246" stroke="{l}" stroke-width="4" '
        'stroke-linecap="round"/>'
    ),
    "sneakers": (
        '<path d="M62 344 Q60 278 84 262 Q104 290 134 278 L160 250 Q206 306 262 318 '
        'Q330 326 340 366 L338 380 H64 Z" fill="{c}"/>'
        '<path d="M60 370 H342 Q346 400 326 402 H76 Q56 400 60 370 Z" fill="#fbfbfa" '
        'stroke="{d}" stroke-width="2"/>'
        '<path d="M62 344 Q60 278 84 262 Q104 290 122 282 L130 368 H62 Z M262 318 Q330 326 340 '
        '366 H278 Q284 336 262 318 Z" fill="{d}"/>'
        '<path d="M160 292 L186 270 M178 308 L204 286 M200 320 L224 300" stroke="{l}" '
        'stroke-width="7" stroke-linecap="round"/>'
        '<path d="M60 386 H342" class="seam"/>'
    ),
    "boots": (
        '<path d="M118 160 H232 L236 310 Q312 320 324 384 H112 Q124 280 118 160 Z" fill="{c}"/>'
        '<path d="M108 380 H328 V404 Q328 412 318 412 H196 L190 400 H164 V416 H108 Z" '
        'fill="{d}"/>'
        '<path d="M156 162 Q152 220 160 268 L196 268 Q204 220 198 162 Z" fill="{d}"/>'
        '<path d="M118 178 H232 M236 310 Q214 316 200 338" class="seam"/>'
        '<path d="M122 160 V140 H142 V160" stroke="{d}" stroke-width="6" fill="none"/>'
    ),
    "bag": (
        '<path d="M142 270 Q142 158 200 158 Q258 158 258 270" stroke="{d}" stroke-width="12" '
        'fill="none"/>'
        '<path d="M96 262 H304 L322 436 Q200 452 78 436 Z" fill="{c}"/>'
        '<path d="M96 262 H304 L307 292 Q200 302 93 292 Z" fill="{d}"/>'
        '<rect x="184" y="284" width="32" height="26" rx="5" fill="{l}"/>'
        '<path d="M88 418 Q200 434 312 418" class="seam"/>'
    ),
    "backpack": (
        '<path d="M170 164 Q170 122 200 122 Q230 122 230 164" stroke="{d}" stroke-width="10" '
        'fill="none"/>'
        '<path d="M108 262 Q108 156 200 156 Q292 156 292 262 V424 Q292 446 270 446 H130 '
        'Q108 446 108 424 Z" fill="{c}"/>'
        '<path d="M132 318 H268 V414 Q268 424 258 424 H142 Q132 424 132 414 Z" fill="{d}"/>'
        '<path d="M124 268 Q200 236 276 268" stroke="{l}" stroke-width="5" '
        'stroke-dasharray="5 3" fill="none"/>'
        '<path d="M132 344 H268" stroke="{l}" stroke-width="4" stroke-dasharray="5 3"/>'
    ),
    "cap": (
        '<path d="M98 334 Q92 210 192 204 Q286 206 290 316 L290 334 Z" fill="{c}"/>'
        '<path d="M196 330 Q282 300 356 346 Q362 362 346 364 Q270 342 190 350 Z" fill="{d}"/>'
        '<path d="M192 204 Q168 262 172 334 M192 204 Q238 254 240 326" class="seam"/>'
        '<circle cx="192" cy="203" r="7" fill="{d}"/>'
    ),
    "scarf": (
        '<path d="M126 176 Q200 130 274 176 Q288 214 262 240 Q200 276 138 240 Q112 214 126 176 Z" '
        'fill="{c}"/>'
        '<path d="M160 244 L142 470 H204 L214 252 Z" fill="{c}" stroke="{d}" stroke-width="2"/>'
        '<path d="M212 250 L228 430 H284 L256 240 Z" fill="{d}"/>'
        '<path d="M134 200 Q200 166 266 200 M136 220 Q200 188 264 220 M146 424 H207 M147 408 H208 '
        'M226 396 H278 M225 382 H276" class="seam"/>'
        '<path d="M146 470 V490 M158 470 V490 M170 470 V490 M182 470 V490 M194 470 V490" '
        'stroke="{c}" stroke-width="5"/>'
    ),
    "mug": (
        '<path d="M268 276 Q338 270 334 338 Q330 392 262 390" stroke="{d}" stroke-width="18" '
        'fill="none"/>'
        '<path d="M106 234 H276 L268 416 Q266 436 246 436 H136 Q116 436 114 416 Z" fill="{c}"/>'
        '<ellipse cx="191" cy="234" rx="85" ry="17" fill="{d}"/>'
        '<path d="M110 290 Q190 306 273 290" stroke="{l}" stroke-width="7" fill="none"/>'
    ),
    "cushion": (
        '<path d="M92 206 Q200 230 308 206 Q286 312 308 418 Q200 394 92 418 Q114 312 92 206 Z" '
        'fill="{c}"/>'
        '<path d="M104 216 Q200 238 296 216 M104 408 Q200 386 296 408" class="seam"/>'
        '<path d="M150 312 L200 262 L250 312 L200 362 Z" fill="none" stroke="{l}" '
        'stroke-width="7"/>'
    ),
}
KINDS = tuple(_SHAPES)


def image_code(kind: str, color: int, number: int, view: int = 0) -> str:
    return f"{10 + KINDS.index(kind)}{color:02}{view}{number % 10_000:04}"


def draw(code: str) -> str:
    """The picture for an image code, as SVG."""
    kind = KINDS[(int(code[:2]) - 10) % len(KINDS)]
    color = COLORS[int(code[2:4]) % len(COLORS)][1]
    view = int(code[4]) % VIEWS
    # The front, a close-up and the mirrored item.
    transform = (
        "translate(200 300) scale(1.08) translate(-200 -300)",
        "translate(200 300) scale(1.9) translate(-200 -270)",
        "translate(400 0) scale(-1 1)",
    )[view]
    shape = (
        _SHAPES[kind]
        .replace("{c}", color)
        .replace("{d}", _shade(color, 0.76))
        .replace("{l}", _shade(color, 1.42))
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 600" width="400" height="600">'
        f"<style>.seam{{fill:none;stroke:{_shade(color, 0.7)};stroke-width:2.5;"
        "stroke-linecap:round}</style>"
        '<rect width="400" height="600" fill="#f1f1ef"/>'
        f'<g transform="{transform}">{shape}</g></svg>'
    )


def _shade(color: str, factor: float) -> str:
    red, green, blue = (int(color[i : i + 2], 16) / 255 for i in (1, 3, 5))
    hue, lightness, saturation = colorsys.rgb_to_hls(red, green, blue)
    channels = colorsys.hls_to_rgb(hue, min(0.93, lightness * factor), saturation)
    return "#" + "".join(f"{round(channel * 255):02x}" for channel in channels)
