import sys,json,math,wave,struct,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'release_tools/media-deps'))
from PIL import Image,ImageDraw,ImageFont,ImageOps
import imageio_ffmpeg as ff
out=ROOT/'releases/media-v9.54';out.mkdir(exist_ok=True)
frames=Path(json.loads((ROOT/'release_tools/media-frames.json').read_text(encoding='utf-8'))['fixture'])
font='C:/Windows/Fonts/msyh.ttc';bold='C:/Windows/Fonts/msyhbd.ttc'
def f(n,b=False):return ImageFont.truetype(bold if b else font,n)
W,H=1920,1080;bg='#f6f1e7';ink='#2d352e';muted='#716b5c';green='#3e604f'
scenes=[('intro',4,'僵尸痒痒鼠',['让日常启动，更有条理','v9.54 · Windows 桌面工具']),('plans',7,'一套方案，一组角色',['角色可加入多个启动方案','拖动排序，分别保存窗口配置','启动间隔与游戏偏好按需设置']),('roles',6,'角色，集中管理',['卡片、列表、表格自由切换','分组整理，单独启动','平安志同步支持分组与方案去重']),('blue-week',7,'蓝票记录，留在本机',['只记录你选择参与的角色','道馆与狭间，按天填写','0、未知、未打，明确区分']),('blue-calendar',6,'从周表，到个人月历',['周视图、每日录入、月历','明细、趋势、统计','多种视角查看你的本地记录']),('settings',7,'设置，归到同一处',['目录、日志、说明、更新、作者','统一入口，分类切换','修复方案改名，优化文字显示']),('outro',8,'v9.54 已发布',['GitHub 搜索 Xirrry / JiangshiYys','下载 ZIP，解压运行 EXE','升级前请备份 data'])]
for idx,(name,duration,title,lines) in enumerate(scenes):
 im=Image.new('RGB',(W,H),bg);d=ImageDraw.Draw(im)
 d.rectangle((0,0,W,12),fill=green);d.text((72,52),'JIANGSHI YYS  /  v9.54',font=f(23,True),fill=green)
 if name in ['intro','outro']:
  d.text((90,285),title,font=f(76,True),fill=ink)
  for j,line in enumerate(lines):d.text((96,430+j*62),line,font=f(31),fill=muted)
  icon=Image.open(ROOT/'assets/app-icon.png').convert('RGBA');icon.thumbnail((450,450),Image.Resampling.LANCZOS);im.paste(icon,(1290,255),icon)
  d.rounded_rectangle((96,715,780,781),radius=12,fill=green);d.text((125,727),'作者 昔乃  ·  个人开发工具',font=f(29),fill='white')
 else:
  d.text((72,230),title,font=f(43,True),fill=ink)
  for j,line in enumerate(lines):
   d.ellipse((75,350+j*87,84,359+j*87),fill=green)
   d.text((105,337+j*87),line,font=f(25),fill=muted)
  shot=Image.open(frames/(name+'.png')).convert('RGB');shot=ImageOps.contain(shot,(1290,850),Image.Resampling.LANCZOS)
  x=560+(1290-shot.width)//2;y=144+(850-shot.height)//2
  d.rounded_rectangle((x-7,y-7,x+shot.width+7,y+shot.height+7),radius=17,fill='#ded3c1');im.paste(shot,(x,y))
 d.text((72,1005),'界面演示 · 使用虚构数据',font=f(22),fill=muted)
 d.text((1400,1005),'实验版本 · 功能以实际为准',font=f(22),fill=muted)
 im.save(out/(name+'.png'))
 if idx==0:im.save(out/'B站封面.png')
print('Scene cards ready',flush=True)
# Original synthetic ambient accompaniment, no third-party music samples.
sr=24000;total=sum(s[1] for s in scenes);audio=out/'original-ambient.wav';chords=[(130.81,164.81,196.00),(110,130.81,164.81),(87.31,110,130.81),(98,123.47,146.83)]
with wave.open(str(audio),'wb') as wav:
 wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(sr);buf=bytearray()
 for n in range(total*sr):
  t=n/sr;ct=t%4;freqs=chords[int(t//4)%4];env=(1-math.exp(-ct*5))*math.exp(-ct*.7);v=sum(math.sin(2*math.pi*q*t)+.18*math.sin(4*math.pi*q*t) for q in freqs)/3
  fade=min(1,t/2,(total-t)/2);buf.extend(struct.pack('<h',int(2200*v*env*max(0,fade))))
 wav.writeframes(buf)
video=out/'僵尸痒痒鼠-v9.54-B站横屏.mp4';fps=24
writer=ff.write_frames(str(video),(W,H),fps=fps,macro_block_size=1,codec='libx264',pix_fmt_out='yuv420p',audio_path=str(audio),audio_codec='aac',output_params=['-preset','fast','-crf','20','-movflags','+faststart','-threads','2']);writer.send(None)
black=Image.new('RGB',(W,H),bg);index=0
for name,duration,_,_ in scenes:
 im=Image.open(out/(name+'.png')).convert('RGB')
 for n in range(duration*fps):
  blend=min(1,n/(fps*.35),(duration*fps-1-n)/(fps*.35));frame=Image.blend(black,im,max(0,blend)) if blend<1 else im.copy();d=ImageDraw.Draw(frame);d.rectangle((0,H-5,int(W*(index+1)/(total*fps)),H),fill=green);writer.send(frame.tobytes());index+=1
 print('Rendered '+name,flush=True)
writer.close()
(out/'B站发布文案.txt').write_text('标题：僵尸痒痒鼠 v9.54｜角色启动方案、蓝票记录与统一设置\n\n个人开发的阴阳师桌面角色与启动方案管理工具。演示使用虚构角色与记录，不包含游戏实战录屏。\n下载与源码：https://github.com/Xirrry/JiangshiYys\n作者：昔乃\n升级前请备份 data。代理与设备功能为实验功能，未经完整测试，不保证可行性或兼容性。\n\n标签建议：阴阳师、桌面工具、个人开发、效率工具\n视频规格：1920×1080，24fps，45秒，字幕，无配音，原创合成背景音乐。\n',encoding='utf-8')
print(str(video),flush=True)
