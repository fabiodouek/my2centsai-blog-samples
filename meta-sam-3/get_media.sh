#!/bin/bash
# Download the test footage and photos from Wikimedia Commons into media/ and cut the clips (needs curl
# and ffmpeg). All public domain (CC0) except the Ljubljana clip (CC BY 3.0, Sounds of Changes).
set -euo pipefail
mkdir -p media && cd media
get() { [ -f "$2" ] || curl -sfL -A "my2cents-samples/1.0" -o "$2" "https://commons.wikimedia.org/wiki/Special:FilePath/$1"; }
get DiagonalCrosswalkYongeDundas.webm toronto.webm            # CC0, Raysonho @ Open Grid Scheduler / Grid Engine
get Road_traffic_on_Stritarjeva_street.webm ljubljana.webm     # CC BY 3.0, Sounds of Changes
get Red_Fire_Hydrant_in_Snow.jpg hydrant.jpg                   # CC0, WindBorneListener
get Converse_red.JPG converse.jpg                              # CC0, Lesekreis
get "Vintage_Camera_(Unsplash).jpg" camera.jpg                 # CC0, James Bold
# a 10-second 1080p clip of the Yonge-Dundas crossing, from 3 s in
ffmpeg -v error -y -ss 3 -i toronto.webm -t 10 -an -c:v libx264 -crf 18 -pix_fmt yuv420p toronto10.mp4
# its first frame, for the image tests
ffmpeg -v error -y -i toronto10.mp4 -frames:v 1 -q:v 2 street.jpg
# 2 min 16 s of street footage at 720p and 24 fps: the whole Toronto clip, then Ljubljana
ffmpeg -v error -y -i toronto.webm -i ljubljana.webm -filter_complex \
  "[0:v]scale=1280:720,fps=24,setsar=1[a];[1:v]scale=1280:720,fps=24,setsar=1[b];[a][b]concat=n=2:v=1[v]" \
  -map "[v]" -c:v libx264 -crf 20 -pix_fmt yuv420p -an long136.mp4
ls -la
