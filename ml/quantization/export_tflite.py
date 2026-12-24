"""Build a Keras version of the 12-16-8-2 MLP and export a fully INT8-quantised TensorFlow Lite model.

STATUS: provided for the TFLite Micro deployment path; requires `pip install tensorflow`. NOT executed in the repository's test run.
    python -m ml.quantization.export_tflite --out ml/exported_models/edge_model_int8.tflite
"""
import argparse

from ml.training.train_numpy import make_dataset


def main() -> None:
    import tensorflow as tf
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="ml/exported_models/edge_model_int8.tflite")
    a = ap.parse_args()
    X, y = make_dataset(1500, 11)
    mean, std = X.mean(0), X.std(0) + 1e-6
    Xn = ((X - mean) / std).astype("float32")
    model = tf.keras.Sequential([tf.keras.layers.Input((12,)), tf.keras.layers.Dense(16, activation="relu"), tf.keras.layers.Dense(8, activation="relu"), tf.keras.layers.Dense(2, activation="softmax")])
    model.compile("adam", "sparse_categorical_crossentropy", metrics=["accuracy"])
    model.fit(Xn, y, epochs=60, batch_size=128, verbose=0)
    conv = tf.lite.TFLiteConverter.from_keras_model(model)
    conv.optimizations = [tf.lite.Optimize.DEFAULT]
    conv.representative_dataset = lambda: ((Xn[i:i + 1],) for i in range(0, 300))
    conv.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
    conv.inference_input_type = conv.inference_output_type = tf.int8
    blob = conv.convert()
    open(a.out, "wb").write(blob)
    print(f"wrote {a.out} ({len(blob)} bytes). Measure flash/arena/latency on the target MCU; host size is not a hardware result.")


if __name__ == "__main__":
    main()
