# Car fingerprint model

`car_features.onnx` turns a picture of a car into 1,280 numbers. `car_pca.npz` boils those down
to the 128 that `speedcam/carprints.py` keeps as the car's fingerprint.

## Where the model comes from

- MobileNetV2 from the ONNX model zoo, <https://github.com/onnx/models>, file
  `validated/vision/classification/mobilenet/model/mobilenetv2-12.onnx` (originally from
  MXNet/Gluon). Licensed under the Apache License 2.0; a copy is in `LICENSE-Apache-2.0.txt`.
- Changed for this project: cut with `onnx.utils.extract_model` so it ends at the output of its
  pooling layer `GlobalAveragePool_97` (tensor `464`) instead of the 1,000 ImageNet classes.
  Nothing else in the network was changed or retrained.

## The 128-number step

`car_pca.npz` holds `mean` (1,280 numbers) and `components` (128 x 1,280), a principal component
analysis fitted on 2,312 daytime car pictures from this camera, December 4 to 9, 2026: each
picture's 1,280 numbers scaled to length 1, the mean taken off, the first 128 components kept
(88% of the variance). Fitted by this project; no pictures are included.
