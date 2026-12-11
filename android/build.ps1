param([string]$Output)
$ErrorActionPreference='Stop'
if(-not $env:JAVA_HOME -or -not $env:ANDROID_HOME){throw 'Set JAVA_HOME and ANDROID_HOME to JDK 21 and Android SDK locations.'}
$javaTools=Join-Path $env:JAVA_HOME 'bin'
$buildTools=Join-Path $env:ANDROID_HOME 'build-tools\36.0.0'
$androidJar=Join-Path $env:ANDROID_HOME 'platforms\android-36\android.jar'
$buildRoot=Join-Path $PSScriptRoot 'build'
if(-not $Output){$Output=Join-Path $buildRoot 'Elleson-Admin-Android-v0.6.0.apk'}
New-Item -ItemType Directory -Force -Path $buildRoot,(Join-Path $buildRoot 'gen'),(Join-Path $buildRoot 'classes'),(Join-Path $buildRoot 'dex') | Out-Null
& "$buildTools\aapt2.exe" compile --dir (Join-Path $PSScriptRoot 'res') -o (Join-Path $buildRoot 'resources.zip')
if($LASTEXITCODE){throw 'Resource compilation failed'}
& "$buildTools\aapt2.exe" link --auto-add-overlay -I $androidJar --manifest (Join-Path $PSScriptRoot 'AndroidManifest.xml') -o (Join-Path $buildRoot 'base.apk') -R (Join-Path $buildRoot 'resources.zip') --java (Join-Path $buildRoot 'gen')
if($LASTEXITCODE){throw 'Resource linking failed'}
$sources=@(Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'src') -Filter '*.java' -Recurse | Select-Object -ExpandProperty FullName)+@(Get-ChildItem -LiteralPath (Join-Path $buildRoot 'gen') -Filter '*.java' -Recurse | Select-Object -ExpandProperty FullName)
& "$javaTools\javac.exe" -encoding UTF-8 --release 8 -classpath $androidJar -d (Join-Path $buildRoot 'classes') @sources
if($LASTEXITCODE){throw 'Java compilation failed'}
& "$javaTools\jar.exe" cf (Join-Path $buildRoot 'classes.jar') -C (Join-Path $buildRoot 'classes') .
if($LASTEXITCODE){throw 'Java archive failed'}
& "$buildTools\d8.bat" --lib $androidJar --min-api 26 --output (Join-Path $buildRoot 'dex') (Join-Path $buildRoot 'classes.jar')
if($LASTEXITCODE){throw 'Android bytecode generation failed'}
Copy-Item -LiteralPath (Join-Path $buildRoot 'base.apk') -Destination (Join-Path $buildRoot 'unsigned.apk') -Force
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive=[IO.Compression.ZipFile]::Open((Join-Path $buildRoot 'unsigned.apk'),[IO.Compression.ZipArchiveMode]::Update)
try{[IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive,(Join-Path $buildRoot 'dex\classes.dex'),'classes.dex')|Out-Null}finally{$archive.Dispose()}
& "$buildTools\zipalign.exe" -f 4 (Join-Path $buildRoot 'unsigned.apk') (Join-Path $buildRoot 'aligned.apk')
if($LASTEXITCODE){throw 'APK alignment failed'}
$signing=Join-Path $PSScriptRoot '.signing'
New-Item -ItemType Directory -Force -Path $signing | Out-Null
$key=Join-Path $signing 'elleson-admin.jks'
$passwordFile=Join-Path $signing 'password.txt'
if(-not(Test-Path -LiteralPath $key)){
 $passwordBytes=New-Object byte[] 32
 [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($passwordBytes)
 [IO.File]::WriteAllText($passwordFile,[Convert]::ToBase64String($passwordBytes))
 $env:ELLESON_KEY_PASS=[IO.File]::ReadAllText($passwordFile)
 & "$javaTools\keytool.exe" -genkeypair -keystore $key -storepass:env ELLESON_KEY_PASS -keypass:env ELLESON_KEY_PASS -alias elleson-admin -dname 'CN=Elleson Admin,O=Elleson,C=ZA' -keyalg RSA -keysize 3072 -validity 10000
 if($LASTEXITCODE){throw 'APK key generation failed'}
}
$env:ELLESON_KEY_PASS=[IO.File]::ReadAllText($passwordFile)
try{
 & "$buildTools\apksigner.bat" sign --ks $key --ks-key-alias elleson-admin --ks-pass env:ELLESON_KEY_PASS --key-pass env:ELLESON_KEY_PASS --out $Output (Join-Path $buildRoot 'aligned.apk')
 if($LASTEXITCODE){throw 'APK signing failed'}
}finally{Remove-Item Env:\ELLESON_KEY_PASS}
& "$buildTools\apksigner.bat" verify --verbose $Output
if($LASTEXITCODE){throw 'APK verification failed'}
Write-Output "APK ready: $Output"
