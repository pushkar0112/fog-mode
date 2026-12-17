# Flight Mode 3D assets and licenses

Flight Mode uses two external CC0 assets. Both are stored locally for the demo build and do not require a runtime network request.

## Commercial passenger aircraft

- **Asset:** Narrow Body Twinjet Airliner (Aircraft Fleet and Airfield)
- **Creator / contributor:** 3D Assets (`@3dassets`), https://3dassets.dev/u/3dassets
- **Source page:** https://3dassets.dev/assets/aircraft-fleet-and-airfield-narrowbody-twinjet-bfa4cd93
- **Original file:** https://cdn.3dassets.dev/assets/32591/v1/model.glb
- **License:** CC0 1.0 Universal (public domain dedication), https://creativecommons.org/publicdomain/zero/1.0/
- **Local file:** `frontend/public/flights/airliner.glb`
- **Details:** 68,780 triangles, 31 meshes, 11 materials, 10 animation clips. Real-world scale in metres. Generic unbranded twin-engine narrow-body airliner with swept wings, winglets, underwing turbofans, fan blades, cockpit glazing, cabin windows, doors, landing gear, and control surfaces.
- **Changes in Fog Mode:** We hide the landing gear meshes for the in-flight configuration, replace the flat palette with PBR paint, metal, and glass materials, and add subtle animating fan discs inside the engine intakes. The aircraft geometry and source model are otherwise unchanged.

## Sky HDRI

- **Asset:** Kloofendal 48d Partly Cloudy (Pure Sky)
- **Authors:** Greg Zaal (original) and Jarod Guest (sky edit), Poly Haven
- **Source page:** https://polyhaven.com/a/kloofendal_48d_partly_cloudy_puresky
- **Original file:** https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/kloofendal_48d_partly_cloudy_puresky_2k.hdr
- **License:** CC0 1.0 Universal, https://polyhaven.com/license
- **Local file:** `frontend/public/flights/sky-kloofendal-2k.hdr`
- **Use:** 2K Radiance HDR environment map for sky background, natural sunlight direction, and PBR reflections on the aircraft.

## Runtime rendering

The scene uses Three.js and React Three Fiber with `GLTFLoader`, PBR materials, an HDRI environment map, and procedural cloud layers with slow drift. Asset loading is lazy and runs only on the Flight Mode route. The existing WebGL fallback and reduced-motion behavior remain in place.
