from pathlib import Path
import json,sys,subprocess,zipfile
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'release_tools/media-deps'))
import imageio_ffmpeg
from PIL import Image,ImageOps
out=Path(json.loads((ROOT/'release_tools/overview-media.json').read_text('utf-8'))['out']);info=json.loads((out/'成片信息.json').read_text('utf-8'));video=Path(info['video']);ff=imageio_ffmpeg.get_ffmpeg_exe()
r=subprocess.run([ff,'-hide_banner','-i',str(video)],capture_output=True);metadata=r.stderr.decode('utf-8','replace');(out/'video-info.txt').write_text(metadata,'utf-8');assert '1920x1080' in metadata and 'h264' in metadata and 'aac' in metadata
check=subprocess.run([ff,'-v','error','-i',str(video),'-f','null','-'],capture_output=True,timeout=45);assert check.returncode==0;assert video.stat().st_size>1000000
frames=[]
for i,second in enumerate((5,17,27,37,48,60)):
 path=out/('check-frame-'+str(i)+'.png');subprocess.run([ff,'-y','-v','error','-ss',str(second),'-i',str(video),'-frames:v','1',str(path)],check=True,capture_output=True);frames.append(ImageOps.contain(Image.open(path).convert('RGB'),(640,360)))
sheet=Image.new('RGB',(1280,1080),'#1E2927')
for i,im in enumerate(frames):sheet.paste(im,((i%2)*640,(i//2)*360))
sheet.save(out/'成片画面核对.png')
with zipfile.ZipFile(out/'B站投稿素材.zip','w',zipfile.ZIP_STORED) as z:
 for name in (video.name,'B站封面-1920x1080.png','B站封面-1200x675.jpg','功能演示字幕.srt','B站发布文案.txt'):z.write(out/name,name)
print('PASS: full video decode, H264/AAC 1080p, six representative frames and publishing bundle',flush=True);print(str(out),flush=True)
