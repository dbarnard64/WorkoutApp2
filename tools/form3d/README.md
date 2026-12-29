# Form library data

`form/` holds everything the 3D form library needs. It is built from
[talktofit-3d-exercises](https://github.com/cihataykas/talktofit-3d-exercises)
at commit 61230a8 (MIT, male body only) and copied here so the app never
depends on that repo.

| in `form/` | what |
|---|---|
| `lifts.json` | the 682 lifts: `[name, id, [[muscle, share]], [[mistake id, region, label]], 1 = stretch/swim/test]` |
| `s0..s6.webp` | their pictures, 100 to a file, 10 x 10, in `lifts.json` order |
| `c/<id>.gz` | one lift's movement |
| `e/<name>.gz`, `r/<name>.gz` | equipment and the four bodies, header and data in one file |
| `male.jpg` | the skin |
| `player.js` | the player and three.js, bundled from the sources in this folder |

Rebuild (needs `numpy`, `esbuild` 0.25, and three 0.188 on `NODE_PATH`):

    python tools/form3d/fixhand.py <clone>     # reshaped gripping hands
    python tools/form3d/pack.py <clone>        # c/, e/, r/, male.jpg
    esbuild tools/form3d/index.js --bundle --minify --format=esm --target=safari16.4 --legal-comments=inline --outfile=form/player.js

`index.js`, `paint.js` and `skin.js` are the original player with its types
stripped; `asset.js` is changed to read the packed files. `fixhand.py` replaces
the gripping hand (the original's index finger was the smallest) with the open
hand curled round the bar: hand points only, movements untouched.

Phones keep these files for good (`sw.js`). After changing any, bump `FORM_V`
in the app or nobody will get the new ones.
