"""RED-CNN model from SSinyu/RED-CNN architecture, integrated for inference.

Checkpoint weights are NOT distributed. Only use weights from trusted sources
with the matching training normalization and architecture.
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pydicom
from pydicom.uid import generate_uid, ExplicitVRLittleEndian

def architecture(torch):
    nn = torch.nn

    class REDCNN(nn.Module):
        def __init__(self, out_ch=96):
            super().__init__()
            self.conv1 = nn.Conv2d(1, out_ch, kernel_size=5)
            self.conv2 = nn.Conv2d(out_ch, out_ch, kernel_size=5)
            self.conv3 = nn.Conv2d(out_ch, out_ch, kernel_size=5)
            self.conv4 = nn.Conv2d(out_ch, out_ch, kernel_size=5)
            self.conv5 = nn.Conv2d(out_ch, out_ch, kernel_size=5)
            self.tconv1 = nn.ConvTranspose2d(out_ch, out_ch, kernel_size=5)
            self.tconv2 = nn.ConvTranspose2d(out_ch, out_ch, kernel_size=5)
            self.tconv3 = nn.ConvTranspose2d(out_ch, out_ch, kernel_size=5)
            self.tconv4 = nn.ConvTranspose2d(out_ch, out_ch, kernel_size=5)
            self.tconv5 = nn.ConvTranspose2d(out_ch, 1, kernel_size=5)
            self.relu = nn.ReLU()

        def forward(self, x):
            r1 = x
            out = self.relu(self.conv1(x))
            out = self.relu(self.conv2(out))
            r2 = out
            out = self.relu(self.conv3(out))
            out = self.relu(self.conv4(out))
            r3 = out
            out = self.relu(self.conv5(out))
            out = self.tconv1(out) + r3
            out = self.tconv2(self.relu(out))
            out = self.tconv3(self.relu(out)) + r2
            out = self.tconv4(self.relu(out))
            out = self.tconv5(self.relu(out)) + r1
            return self.relu(out)

    return REDCNN

def infer(files, checkpoint, output_dir, variant, norm_min=-1024, norm_max=3072):
    import torch
    checkpoint = Path(checkpoint).resolve()
    if not checkpoint.is_file():
        raise FileNotFoundError(f"Checkpoint RED-CNN chưa có: {checkpoint}")
    if not norm_max > norm_min:
        raise ValueError("Khoảng chuẩn hóa HU không hợp lệ.")
    # weights_only=True prevents execution of arbitrary pickle objects.
    weights = torch.load(str(checkpoint), map_location="cpu", weights_only=True)
    if not isinstance(weights, dict):
        raise ValueError("Checkpoint không phải state_dict RED-CNN.")
    if "state_dict" in weights and isinstance(weights["state_dict"], dict):
        weights = weights["state_dict"]
    weights = {k.removeprefix("module."): v for k, v in weights.items()}
    model = architecture(torch)().to("cuda" if torch.cuda.is_available() else "cpu")
    model.load_state_dict(weights, strict=True)
    model.eval()
    result_dir = Path(output_dir)
    result_dir.mkdir(parents=True, exist_ok=True)
    device = next(model.parameters()).device
    records = []
    derived_dir = result_dir / "derived_dicom"
    derived_dir.mkdir(exist_ok=True)
    derived_series_uid = generate_uid()
    with torch.inference_mode():
        for index, path in enumerate(files):
            ds = pydicom.dcmread(str(path))
            arr = np.asarray(ds.pixel_array)
            if arr.ndim != 2 or min(arr.shape) < 41:
                raise ValueError("RED-CNN yêu cầu một ảnh CT 2D kích thước tối thiểu 41x41.")
            hu = arr.astype(np.float32) * float(getattr(ds, "RescaleSlope", 1)) + float(getattr(ds, "RescaleIntercept", 0))
            scaled = (hu - norm_min) / (norm_max - norm_min)
            x = torch.from_numpy(scaled).unsqueeze(0).unsqueeze(0).to(device)
            y = model(x).squeeze().cpu().numpy()
            denoised_hu = (y * (norm_max - norm_min) + norm_min).astype(np.float32)
            filename = f"{index:05d}.npy"
            np.save(result_dir / filename, denoised_hu)
            # Preserve geometry for downstream Sybil; generate derived image UIDs.
            derived = ds.copy()
            derived.PixelData = np.rint(np.clip(
                denoised_hu, -32768, 32767
            )).astype("<i2").tobytes()
            derived.BitsAllocated = 16
            derived.BitsStored = 16
            derived.HighBit = 15
            derived.PixelRepresentation = 1
            derived.RescaleSlope = 1
            derived.RescaleIntercept = 0
            derived.PhotometricInterpretation = "MONOCHROME2"
            derived.SeriesInstanceUID = derived_series_uid
            derived.SOPInstanceUID = generate_uid()
            derived.ImageType = ["DERIVED", "SECONDARY", "LUNGAI_REDCNN"]
            derived.SeriesDescription = f"LungAI RED-CNN {variant} research derived"
            derived.DerivationDescription = "Experimental RED-CNN processing; not for clinical use"
            if getattr(derived, "file_meta", None) is not None:
                derived.file_meta.MediaStorageSOPInstanceUID = derived.SOPInstanceUID
                derived.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
            derived.save_as(
                str(derived_dir / f"{index:05d}.dcm"),
                enforce_file_format=True,
            )
            records.append(filename)
    sha = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    return {
        "variant": variant,
        "checkpoint_sha256": sha,
        "checkpoint_path": str(checkpoint),
        "normalization_hu": [norm_min, norm_max],
        "slice_count": len(records),
        "output_directory": str(result_dir),
        "derived_dicom_directory": str(derived_dir),
        "format": "float32 HU arrays (not derived DICOM)",
    }

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="Directory of ordered DICOM files")
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--variant", required=True, choices=["v1", "v2"])
    parser.add_argument("--norm-min", type=float, default=-1024)
    parser.add_argument("--norm-max", type=float, default=3072)
    args = parser.parse_args()
    files = sorted(Path(args.input).glob("*.dcm"))
    if not files:
        raise ValueError("Không có DICOM để chạy RED-CNN.")
    result = infer(files, args.checkpoint, args.output, args.variant, args.norm_min, args.norm_max)
    print(json.dumps(result, ensure_ascii=False))

if __name__ == "__main__":
    main()
