from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
import zipfile
import os
import shutil
from datetime import datetime, timedelta
from typing import List, Optional
import json
from pathlib import Path
import io
from image_processor import ImageProcessor

app = FastAPI()

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = "uploads"
PROCESSED_DIR = "processed"
OUTPUT_DIR = "output"

# Ensure directories exist
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(PROCESSED_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

def generate_date_range(start_date: str, end_date: str, exclude_days: List[str], exclude_dates: List[str]) -> List[str]:
    """Generate date range excluding specified days and dates"""
    start = datetime.strptime(start_date, "%d-%m-%y")
    end = datetime.strptime(end_date, "%d-%m-%y")

    date_list = []
    current = start

    # Convert exclude_days to lowercase for comparison
    exclude_days_lower = [day.lower() for day in exclude_days]

    # Convert exclude_dates to datetime objects
    excluded_datetime = []
    for date_str in exclude_dates:
        try:
            excluded_datetime.append(datetime.strptime(date_str, "%d-%m-%y"))
        except:
            pass

    while current <= end:
        # Check if day of week is excluded
        day_name = current.strftime("%A").lower()

        # Check if specific date is excluded
        is_excluded_date = any(current.date() == exc.date() for exc in excluded_datetime)

        if day_name not in exclude_days_lower and not is_excluded_date:
            date_list.append(current.strftime("%d-%m-%y"))

        current += timedelta(days=1)

    return date_list

def generate_powershell_script(start_time: str, end_time: str) -> str:
    """Generate PowerShell script with the provided time range"""
    return f'''# PowerShell Script for Updating File Timestamps
# Generated with time range: {start_time} to {end_time}

$rootPath = if ($PSScriptRoot) {{ $PSScriptRoot }} else {{ (Get-Location).Path }}

if (-not (Test-Path -Path $rootPath)) {{
    Write-Error "Current path '$rootPath' does not exist. Exiting."
    exit 1
}}

Write-Host "Current working folder: $rootPath" -ForegroundColor Cyan

$startTimeStr = "{start_time}"
$endTimeStr   = "{end_time}"

function Try-Parse-Time($s, [ref]$out) {{
    $sTrim = $s.Trim()
    try {{
        $dt = [DateTime]::Parse($sTrim, [System.Globalization.CultureInfo]::InvariantCulture)
        $out.Value = $dt
        return $true
    }} catch {{
        $formats = @("h:mmtt","hh:mmtt","h:mm tt","hh:mm tt","H:mm","HH:mm","htt","h tt")
        foreach ($fmt in $formats) {{
            try {{
                $dt = [DateTime]::ParseExact($sTrim, $fmt, [System.Globalization.CultureInfo]::InvariantCulture)
                $out.Value = $dt
                return $true
            }} catch {{ }}
        }}
    }}
    return $false
}}

$refStart = New-Object System.Object
$refEnd = New-Object System.Object

if (-not (Try-Parse-Time $startTimeStr ([ref]$refStart))) {{
    Write-Error "Could not parse start time '$startTimeStr'."
    exit 1
}}
if (-not (Try-Parse-Time $endTimeStr ([ref]$refEnd))) {{
    Write-Error "Could not parse end time '$endTimeStr'."
    exit 1
}}

$startTimeDT = $refStart
$endTimeDT   = $refEnd

$startSpan = $startTimeDT.TimeOfDay
$endSpan   = $endTimeDT.TimeOfDay

$exts = @('.jpg','.jpeg','.png','.gif','.bmp','.tif','.tiff')

function Get-RandomTimespanBetween($startSpan, $endSpan) {{
    $startSec = [int]$startSpan.TotalSeconds
    $endSec   = [int]$endSpan.TotalSeconds

    if ($startSec -le $endSec) {{
        $range = $endSec - $startSec
        $rand = Get-Random -Minimum 0 -Maximum ($range + 1)
        return [TimeSpan]::FromSeconds($startSec + $rand)
    }} else {{
        $secondsInDay = 24*60*60
        $range = ($endSec + $secondsInDay) - $startSec
        $rand = Get-Random -Minimum 0 -Maximum ($range + 1)
        $secOfDay = ($startSec + $rand) % $secondsInDay
        return [TimeSpan]::FromSeconds($secOfDay)
    }}
}}

Write-Host "`nProcessing folders in: $rootPath"
Write-Host "Time range: $($startSpan)  ->  $($endSpan)`n"

Get-ChildItem -Path $rootPath -Directory -Force | ForEach-Object {{
    $folder = $_
    $folderName = $folder.Name

    if ($folderName -match '^\\d{{2}}-\\d{{2}}-\\d{{2,4}}$') {{
        $folderDate = $null
        $success = $false
        foreach ($fmt in @("dd-MM-yy","dd-MM-yyyy")) {{
            try {{
                $folderDate = [DateTime]::ParseExact($folderName, $fmt, [System.Globalization.CultureInfo]::InvariantCulture)
                $success = $true
                break
            }} catch {{ }}
        }}
        if (-not $success) {{
            Write-Warning "Skipped folder '$folderName' (date parse failed)."
            return
        }}

        $files = Get-ChildItem -Path $folder.FullName -File -Force -ErrorAction SilentlyContinue
        if ($files.Count -eq 0) {{
            Write-Host "No files in folder $folderName"
        }}

        foreach ($f in $files) {{
            try {{
                if ($exts -contains $f.Extension.ToLower()) {{
                    $randSpan = Get-RandomTimespanBetween -startSpan $startSpan -endSpan $endSpan
                    $newDT = [DateTime]::New($folderDate.Year, $folderDate.Month, $folderDate.Day).Add($randSpan)

                    [System.IO.File]::SetCreationTime($f.FullName, $newDT)
                    [System.IO.File]::SetLastWriteTime($f.FullName, $newDT)
                    [System.IO.File]::SetLastAccessTime($f.FullName, $newDT)

                    Write-Host "$($f.Name) -> $($newDT)"
                }} else {{
                    Write-Host " - skipped (not image): $($f.Name)"
                }}
            }} catch {{
                Write-Warning "Error updating file '$($f.FullName)': $($_.Exception.Message)"
            }}
        }}

        try {{
            $folderDT = [DateTime]::New($folderDate.Year, $folderDate.Month, $folderDate.Day, 12, 0, 0)
            [System.IO.Directory]::SetCreationTime($folder.FullName, $folderDT)
            [System.IO.Directory]::SetLastWriteTime($folder.FullName, $folderDT)
            [System.IO.Directory]::SetLastAccessTime($folder.FullName, $folderDT)
            Write-Host "Folder timestamps set for '$folderName' -> $folderDT"
        }} catch {{
            Write-Warning "Could not set timestamps for folder '$folderName': $($_.Exception.Message)"
        }}
    }} else {{
        Write-Host "⏭ Skipping folder '$folderName' (name not dd-MM-yy or dd-MM-yyyy)"
    }}
}}

Write-Host "`n✅ Done." -ForegroundColor Green
'''

@app.post("/process")
async def process_folders(
    file: UploadFile = File(...),
    use_range: str = Form(...),
    start_date: Optional[str] = Form(None),
    end_date: Optional[str] = Form(None),
    start_time: Optional[str] = Form(None),
    end_time: Optional[str] = Form(None),
    exclude_days: Optional[str] = Form(None),
    exclude_dates: Optional[str] = Form(None)
):
    """Process uploaded folders/zip file"""

    use_range_bool = use_range.lower() == "true"

    # Clean up previous uploads
    for dir_path in [UPLOAD_DIR, PROCESSED_DIR, OUTPUT_DIR]:
        for item in os.listdir(dir_path):
            item_path = os.path.join(dir_path, item)
            if os.path.isfile(item_path):
                os.unlink(item_path)
            elif os.path.isdir(item_path):
                shutil.rmtree(item_path)

    # Save uploaded file
    upload_path = os.path.join(UPLOAD_DIR, file.filename)
    with open(upload_path, "wb") as buffer:
        content = await file.read()
        buffer.write(content)

    # Extract zip file
    extract_path = os.path.join(UPLOAD_DIR, "extracted")
    os.makedirs(extract_path, exist_ok=True)

    try:
        with zipfile.ZipFile(upload_path, 'r') as zip_ref:
            zip_ref.extractall(extract_path)
    except:
        raise HTTPException(status_code=400, detail="Invalid zip file")

    # Get list of folders
    folders = []
    for item in os.listdir(extract_path):
        item_path = os.path.join(extract_path, item)
        if os.path.isdir(item_path):
            folders.append(item)

    # Filter out __MACOSX and hidden folders
    folders = [f for f in folders if not f.startswith('.') and f != '__MACOSX']
    folders.sort()

    if not folders:
        raise HTTPException(status_code=400, detail="No folders found in zip file")

    # Handle date range logic
    if use_range_bool:
        if not start_date or not end_date:
            raise HTTPException(status_code=400, detail="Start date and end date required when using range")

        if not start_time or not end_time:
            raise HTTPException(status_code=400, detail="Start time and end time required when using range")

        exclude_days_list = json.loads(exclude_days) if exclude_days else []
        exclude_dates_list = json.loads(exclude_dates) if exclude_dates else []

        date_list = generate_date_range(start_date, end_date, exclude_days_list, exclude_dates_list)

        if len(date_list) != len(folders):
            return {
                "success": False,
                "error": f"Date range mismatch: {len(date_list)} dates generated but {len(folders)} folders provided",
                "expected_dates": len(date_list),
                "provided_folders": len(folders)
            }

        folder_date_mapping = {folders[i]: date_list[i] for i in range(len(folders))}
    else:
        # Use original folder names as dates
        folder_date_mapping = {folder: folder for folder in folders}

    # Process each folder
    processor = ImageProcessor()
    output_zip_path = os.path.join(OUTPUT_DIR, "processed_folders.zip")

    # Create a completely new approach - create the ZIP step by step
    print(f"🚀 Starting ZIP creation process...")
    
    # First, create the ZIP file
    with zipfile.ZipFile(output_zip_path, 'w', zipfile.ZIP_DEFLATED) as output_zip:
        
        # STEP 1: Add PowerShell script FIRST (this is crucial)
        if use_range_bool and start_time and end_time:
            powershell_script_content = generate_powershell_script(start_time, end_time)
            print(f"📝 Adding PowerShell script with times: {start_time} - {end_time}")
            
            # Use writestr to directly add the script content
            output_zip.writestr("timestamp-updater.ps1", powershell_script_content)
            print("✅ PowerShell script added to ZIP")
        
        # STEP 2: Process and add images
        print(f"🖼️ Processing {len(folder_date_mapping)} folders...")
        
        for original_folder, date_str in folder_date_mapping.items():
            original_path = os.path.join(extract_path, original_folder)
            
            # Get all image files
            image_files = []
            for file_name in os.listdir(original_path):
                if file_name.lower().endswith(('.jpg', '.jpeg', '.png', '.tiff', '.bmp')):
                    image_files.append(file_name)
            
            print(f"📁 Processing folder '{original_folder}' -> '{date_str}' with {len(image_files)} images")
            
            # Process each image and add to ZIP
            for image_file in image_files:
                image_path = os.path.join(original_path, image_file)
                
                try:
                    # Process image (modify EXIF, add watermark)
                    processed_image_data = processor.process_image(image_path, date_str)
                    
                    # Create the path in ZIP
                    arcname = os.path.join(date_str, image_file)
                    
                    # Add to zip using writestr with the processed data
                    output_zip.writestr(arcname, processed_image_data)
                    
                except Exception as e:
                    print(f"❌ Error processing {image_file}: {e}")
                    continue
        
        # STEP 3: Verify what's in the ZIP
        zip_contents = output_zip.namelist()
        print(f"📦 ZIP creation complete! Total files: {len(zip_contents)}")
        print("📁 Contents of ZIP file:")
        for file_name in zip_contents:
            print(f"   - {file_name}")
        
        # Check if PowerShell script is in the ZIP
        if "timestamp-updater.ps1" in zip_contents:
            print("🎉 SUCCESS: PowerShell script is in the ZIP file!")
        else:
            print("❌ WARNING: PowerShell script is NOT in the ZIP file!")

    return {
        "success": True,
        "message": "Processing complete",
        "download_url": "/download"
    }

@app.get("/download")
async def download_processed():
    """Download processed zip file"""
    output_path = os.path.join(OUTPUT_DIR, "processed_folders.zip")

    if not os.path.exists(output_path):
        raise HTTPException(status_code=404, detail="No processed file available")

    # Verify the ZIP contents before sending
    try:
        with zipfile.ZipFile(output_path, 'r') as zip_file:
            contents = zip_file.namelist()
            print(f"📦 Downloading ZIP with {len(contents)} files:")
            for file in contents:
                print(f"   - {file}")
    except Exception as e:
        print(f"❌ Error reading ZIP before download: {e}")

    return FileResponse(
        output_path,
        media_type="application/zip",
        filename="processed_folders.zip"
    )

@app.get("/")
async def root():
    return {"message": "Image Processor API"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)