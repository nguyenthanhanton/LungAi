# Download official model source/bundle; does not distribute patient data or RED-CNN checkpoint weights.
param(
    [switch]$SkipMONAI
)
$ErrorActionPreference = "Stop"
$project = Split-Path -Parent $PSScriptRoot
$external = Join-Path $project "external"
New-Item -ItemType Directory -Force -Path $external | Out-Null

function Get-Repo($url, $name) {
    $target = Join-Path $external $name
    if (Test-Path $target) {
        Write-Host "Already exists: $target"
    } else {
        git clone $url $target
        if ($LASTEXITCODE -ne 0) { throw "Failed to clone $url" }
    }
}
Get-Repo "https://github.com/SSinyu/RED-CNN.git" "RED-CNN"
Get-Repo "https://github.com/reginabarzilaygroup/Sybil.git" "Sybil"

if (-not $SkipMONAI) {
    $bundle = Join-Path $external "monai_lung_nodule"
    New-Item -ItemType Directory -Force -Path $bundle | Out-Null
    Write-Host "Downloading MONAI bundle from Hugging Face (may be large)."
    & hf download MONAI/lung_nodule_ct_detection --local-dir $bundle
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "MONAI bundle download failed. Install CLI: python -m pip install 'huggingface_hub[cli]'"
    }
}
Write-Host ""
Write-Host "Model code download completed."
Write-Host "RED-CNN pretrained v1/v2 checkpoint files are NOT guaranteed by these clones."
Write-Host "Sybil checkpoints may auto-download on first official model load."
Write-Host "Do not commit external/, checkpoints or DICOM data into Git."
