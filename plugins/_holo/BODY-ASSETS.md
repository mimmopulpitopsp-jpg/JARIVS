# Body Lab

The static athlete in `athlete.glb` comes from [Mint, Male Athlete Character](https://mint.gg/free-3d-models/male-athlete-character) under CC0. The tinted areas mark approximate workout groups. They are not anatomical measurements.

`body-three.js` is a local ES module containing the parts of Three.js 0.160.0 used by the viewer. See THREE-LICENSE.txt. To regenerate it, install three@0.160.0 and esbuild@0.25.12 in a separate build directory, put the following in entry.js, and run `npx esbuild entry.js --bundle --minify --format=esm --outfile=body-three.js`.

```js
export { Scene, PerspectiveCamera, WebGLRenderer, HemisphereLight, DirectionalLight, Raycaster, Color, Float32BufferAttribute, Mesh, MeshBasicMaterial, DoubleSide } from "three";
export { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
```
