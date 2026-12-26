# Third-party notices

Sycamo is released under the Functional Source License, Version 1.1, MIT Future License (FSL-1.1-MIT, see [LICENSE](LICENSE)). The package bundles eight font families. Model weights are not bundled: `sycamo models` downloads each file from its original publisher and checks its SHA-256 before first use. This file lists every third-party component, its licence and its source.

## Bundled fonts

The fonts in [`src/sycamo/fonts/`](src/sycamo/fonts) are distributed under the SIL Open Font License, Version 1.1. Each licence text sits next to its font. The PDFs that Sycamo writes embed subsets of these fonts, which the licence permits.

| Font | Files | Copyright | Licence text |
| --- | --- | --- | --- |
| Bodoni Moda | `BodoniModa.ttf`, `BodoniModa-Italic.ttf` | Copyright 2020 The Bodoni Moda Project Authors ([indestructible-type/Bodoni](https://github.com/indestructible-type/Bodoni)) | `Bodoni-license.txt` |
| DM Serif Display | `DMSerifDisplay-Regular.ttf`, `DMSerifDisplay-Italic.ttf` | Copyright 2014-2018 Adobe, with Reserved Font Name "Source". Copyright 2019 Google LLC | `DM-license.txt` |
| Noto Serif SC | `NotoSerifSC.ttf` | Copyright 2012 Google Inc. | `SC-license.txt` |
| Allura | `Allura-Regular.ttf` | Copyright 2010 The Allura Project Authors ([googlefonts/allura](https://github.com/googlefonts/allura)) | `Allura-license.txt` |
| Ma Shan Zheng | `MaShanZheng-Regular.ttf` | Copyright 2018 The Ma Shan Zheng Project Authors ([googlefonts/mashanzheng](https://github.com/googlefonts/mashanzheng)) | `MaShanZheng-license.txt` |
| Noto Sans SC, cut | `NotoSansSC.ttf` | Copyright 2014-2021 Adobe, with Reserved Font Name "Source" | `NotoSansSC-license.txt` |
| DM Sans | `DMSans.ttf` | Copyright 2014 The DM Sans Project Authors ([googlefonts/dm-fonts](https://github.com/googlefonts/dm-fonts)) | `DMSans-license.txt` |
| DM Mono | `DMMono-Regular.ttf`, `DMMono-Medium.ttf` | Copyright 2020 The DM Mono Project Authors ([googlefonts/dm-mono](https://github.com/googlefonts/dm-mono)) | `DMMono-license.txt` |

`NotoSansSC.ttf` is the variable Noto Sans SC of [google/fonts](https://github.com/google/fonts/tree/main/ofl/notosanssc), cut with fontTools to the 8,105 characters of the Table of General Standard Chinese Characters (the Unihan field `kTGH`), the characters of GB 2312, the 5,401 frequent characters of Big5, Latin, kana, punctuation and common symbols. The cut keeps its weight axis, layout features and vertical metrics, and none of its names uses the Reserved Font Name.

## Model weights

None of these files is stored in this repository or in the Python package.

| Role | Model | Local file | Size | Licence | Source |
| --- | --- | --- | --- | --- | --- |
| Orientation | TinyLens image-orientation-small, quantised (DINOv2 ViT-S/14 base) | `orientation.onnx` | 22 MB | Apache-2.0 | [tinylens/image-orientation-small](https://huggingface.co/tinylens/image-orientation-small) |
| Scene embeddings | DINOv2-small (Meta AI), ONNX export by Xenova | `scene.onnx` | 88 MB | Apache-2.0 | [Xenova/dinov2-small](https://huggingface.co/Xenova/dinov2-small), from [facebook/dinov2-small](https://huggingface.co/facebook/dinov2-small) |
| People detection | YOLOX (Megvii), OpenCV Zoo release 2022nov | `people.onnx` | 36 MB | Apache-2.0 | [opencv_zoo/object_detection_yolox](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_yolox) |
| Topics, optional | CLIP ViT-B/32 (OpenAI), quantised ONNX export by Xenova | `extra/image.onnx`, `extra/text.onnx`, `extra/tokenizer.json` | 156 MB | MIT | [Xenova/clip-vit-base-patch32](https://huggingface.co/Xenova/clip-vit-base-patch32) |
| Aesthetic score, optional | LAION aesthetic predictor, linear head for ViT-B/32 | `extra/aesthetic.pth` | 3 KB | MIT | [LAION-AI/aesthetic-predictor](https://github.com/LAION-AI/aesthetic-predictor) |
| Face detection, optional | YuNet, OpenCV Zoo release 2023mar | `extra/yunet.onnx` | 0.2 MB | MIT | [opencv_zoo/face_detection_yunet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) |
| Recurring faces, optional | SFace, OpenCV Zoo release 2021dec | `extra/sface.onnx` | 39 MB | Apache-2.0 | [opencv_zoo/face_recognition_sface](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface) |
| Expressions, optional | Facial expression recognition (Progressive Teacher, MobileFaceNet backbone), OpenCV Zoo release 2022july | `extra/feelings.onnx` | 4.8 MB | Apache-2.0 | [opencv_zoo/facial_expression_recognition](https://github.com/opencv/opencv_zoo/tree/main/models/facial_expression_recognition) |
| Punctuation, optional | CT-Transformer zh-en, vocab 272727 (FunASR, Alibaba DAMO Academy), sherpa-onnx export 2024-04-12 | `punct.onnx` | 294 MB (279 MB download) | Apache-2.0 on its [ModelScope page](https://modelscope.cn/models/iic/punc_ct-transformer_zh-cn-common-vocab272727-pytorch). The FunASR model agreement also asks users to keep the model name and credit its authors, as done here | [k2-fsa/sherpa-onnx punctuation models](https://github.com/k2-fsa/sherpa-onnx/releases/tag/punctuation-models) |
| Speech recognition, optional | Whisper large-v3 (OpenAI), CTranslate2 conversion by SYSTRAN | downloaded by faster-whisper | about 3 GB | MIT | [Systran/faster-whisper-large-v3](https://huggingface.co/Systran/faster-whisper-large-v3) |

When the optional face model has not run, OpenCV's bundled frontal-face Haar cascade supplies the face boxes that protect people from crops. It ships inside the OpenCV wheel under OpenCV's own licence.

## Place names

Not bundled. `sycamo places <country code>` downloads one country file from the [GeoNames](https://www.geonames.org) gazetteer ([download server](https://download.geonames.org/export/dump/)), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Builds read the file offline to propose names for the stops of a day. A book that prints such names should credit GeoNames.

Not bundled. `sycamo places <country code> --osm <extract>` reads an [OpenStreetMap](https://www.openstreetmap.org) extract of one country that the user downloads, such as one of the [Geofabrik extracts](https://download.geofabrik.de), and keeps its named places, streets and districts in tiles in the model folder. Builds read the tiles offline to name the visits within a stop. OpenStreetMap data is © OpenStreetMap contributors and available under the [Open Database License](https://opendatacommons.org/licenses/odbl/) ([copyright and licence](https://www.openstreetmap.org/copyright)). A book that prints such names should carry the credit "© OpenStreetMap contributors".

## Python dependencies

Installed by pip from PyPI and not redistributed here. Binary wheels may bundle further libraries under their own licences, noted where relevant.

| Package | Licence | Used for |
| --- | --- | --- |
| [numpy](https://numpy.org) | BSD-3-Clause | Arrays and statistics |
| [Pillow](https://python-pillow.github.io) | MIT-CMU | Decoding, ICC colour conversion, JPEG output |
| [pi-heif](https://github.com/bigcat88/pillow_heif) | BSD-3-Clause. Its wheels bundle libheif and libde265 (LGPL-3.0) | HEIC and HEIF decoding |
| [opencv-python-headless](https://github.com/opencv/opencv-python) | Apache-2.0 | Line segments, SIFT, homography, optical flow, warps, DNN helpers, face models |
| [onnxruntime](https://onnxruntime.ai) | MIT | Running the ONNX models on CPU |
| [ReportLab](https://www.reportlab.com/opensource/) | BSD-3-Clause | Composing the PDF pages |
| [fontTools](https://github.com/fonttools/fonttools) | MIT | Subsetting Noto Serif SC per book, instancing the variable fonts |
| [pypdf](https://github.com/py-pdf/pypdf) | BSD-3-Clause | Joining pages into spreads, chapter bookmarks |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | Apache-2.0 or BSD-3-Clause. PDFium is BSD-3-Clause | Rendering finished PDFs for the automatic checks |
| [opencc-python-reimplemented](https://github.com/yichen0831/opencc-python) | Apache-2.0 | Converting recogniser output to simplified Chinese |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), extra `punctuation` | Apache-2.0 | Running the punctuation model |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper), extra `voice` | MIT | Speech recognition |
| [PyAV](https://github.com/PyAV-Org/PyAV), extras `voice` and `video` | BSD-3-Clause. Its wheels bundle FFmpeg (LGPL) | Decoding recordings and video clips |
| [huggingface_hub](https://github.com/huggingface/huggingface_hub), extra `voice` | Apache-2.0 | Downloading the Whisper weights |
| [pyosmium](https://osmcode.org/pyosmium), extra `osm` | BSD-2-Clause. Its wheels bundle bzip2 and LZ4 under their own BSD-style licences | Reading OpenStreetMap extracts |

## Example material

The photographs, voice memos, transcripts and day titles in [`examples/lisboa-porto/`](examples/lisboa-porto) are licensed separately under CC BY-NC 4.0. The memos were synthesised with [Kokoro-82M v1.1-zh](https://huggingface.co/hexgrad/Kokoro-82M-v1.1-zh) (Apache-2.0), run through the int8 sherpa-onnx export. Kokoro is not a dependency of Sycamo. See the [example README](examples/lisboa-porto/README.md) for provenance.
