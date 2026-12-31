param([Parameter(Mandatory=$true)][string]$InputPng,[Parameter(Mandatory=$true)][string]$OutputIco)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Drawing
$sourceIcon=[System.Drawing.Image]::FromFile($InputPng)
$iconImages=New-Object 'System.Collections.Generic.List[byte[]]'
$iconSizes=@(16,20,24,32,40,48,64,128,256)
try {
    foreach($iconSize in $iconSizes) {
        $bitmapIcon=New-Object System.Drawing.Bitmap($iconSize,$iconSize,[System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
        $graphicsIcon=[System.Drawing.Graphics]::FromImage($bitmapIcon)
        $memoryIcon=New-Object System.IO.MemoryStream
        try {
            $graphicsIcon.CompositingMode=[System.Drawing.Drawing2D.CompositingMode]::SourceCopy
            $graphicsIcon.InterpolationMode=[System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
            $graphicsIcon.PixelOffsetMode=[System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
            $graphicsIcon.DrawImage($sourceIcon,0,0,$iconSize,$iconSize)
            $bitmapIcon.Save($memoryIcon,[System.Drawing.Imaging.ImageFormat]::Png)
            $iconImages.Add($memoryIcon.ToArray())
        } finally {$graphicsIcon.Dispose();$bitmapIcon.Dispose();$memoryIcon.Dispose()}
    }
    $fileIcon=[System.IO.File]::Open($OutputIco,[System.IO.FileMode]::CreateNew)
    $writerIcon=New-Object System.IO.BinaryWriter($fileIcon)
    try {
        $writerIcon.Write([uint16]0);$writerIcon.Write([uint16]1);$writerIcon.Write([uint16]$iconSizes.Count)
        $iconOffset=6+16*$iconSizes.Count
        for($iconIndex=0;$iconIndex -lt $iconSizes.Count;$iconIndex++) {
            $dimensionIcon=if($iconSizes[$iconIndex] -eq 256){0}else{$iconSizes[$iconIndex]}
            $writerIcon.Write([byte]$dimensionIcon);$writerIcon.Write([byte]$dimensionIcon)
            $writerIcon.Write([byte]0);$writerIcon.Write([byte]0)
            $writerIcon.Write([uint16]1);$writerIcon.Write([uint16]32)
            $writerIcon.Write([uint32]$iconImages[$iconIndex].Length);$writerIcon.Write([uint32]$iconOffset)
            $iconOffset+=$iconImages[$iconIndex].Length
        }
        foreach($iconBytes in $iconImages){$writerIcon.Write($iconBytes)}
    } finally {$writerIcon.Dispose();$fileIcon.Dispose()}
} finally {$sourceIcon.Dispose()}
Write-Output 'Created 9-size Windows ICO (16 to 256 px).'
