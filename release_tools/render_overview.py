from pathlib import Path
import json,sys,subprocess
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'release_tools/media-deps'))
from PIL import Image,ImageDraw,ImageFont,ImageOps
import imageio_ffmpeg
out=Path(json.loads((ROOT/'release_tools/overview-media.json').read_text('utf-8'))['out']);data=json.loads((out/'timeline.json').read_text('utf-8'));scenes=data['scenes'];scenes[0]['start']=0;duration=scenes[-1]['end']-1.5;ffmpeg=imageio_ffmpeg.get_ffmpeg_exe()
font='C:/Windows/Fonts/msyh.ttc';bold='C:/Windows/Fonts/msyhbd.ttc'
def f(size,b=False):return ImageFont.truetype(bold if b else font,size)
cover=Image.new('RGB',(1920,1080),'#F1E9DB');d=ImageDraw.Draw(cover)
d.rectangle((0,0,24,1080),fill='#A84532');d.rounded_rectangle((80,72,385,120),radius=24,fill='#E4D4BE');d.text((101,80),'个人开发 · 桌面工具',font=f(24,True),fill='#785E43')
d.text((80,160),'僵尸痒痒鼠',font=f(66,True),fill='#3F3329');d.text((72,292),'多开管理',font=f(132,True),fill='#3F3329');d.text((72,452),'道馆记账',font=f(132,True),fill='#A84532')
d.text((85,660),'角色 · 方案 · 排列 · 周报 / 月报',font=f(32),fill='#78634D');d.rounded_rectangle((82,790,775,870),radius=14,fill='#3F584C');d.text((112,808),'主要功能演示  /  Windows',font=f(34,True),fill='#FFF6E9');d.text((87,969),'作者 昔乃',font=f(29),fill='#87705A')
shot=Image.open(out/'windows.png').convert('RGB');shot=ImageOps.contain(shot,(970,640),Image.Resampling.LANCZOS);x=905;y=315
d.rounded_rectangle((x-10,y-10,x+shot.width+10,y+shot.height+10),radius=17,fill='#A38B6D');cover.paste(shot,(x,y))
icon=Image.open(ROOT/'assets/app-icon.png').convert('RGBA');icon.thumbnail((185,185),Image.Resampling.LANCZOS);cover.paste(icon,(1660,80),icon)
d.text((955,915),'把角色、窗口和记录整理好',font=f(36,True),fill='#4A5142')
cover.save(out/'B站封面-1920x1080.png');cover.resize((1200,675),Image.Resampling.LANCZOS).save(out/'B站封面-1200x675.jpg',quality=95)
inputs=['-i',data['video']];filters=['[0:v]scale=1728:972,pad=1920:1080:96:54:color=0x1E2927,setsar=1[base]'];previous='base'
for i,scene in enumerate(scenes):
 im=Image.new('RGBA',(1920,1080),(0,0,0,0));d=ImageDraw.Draw(im);d.rectangle((0,0,1920,54),fill='#1E2927');d.rectangle((0,1026,1920,1080),fill='#1E2927')
 d.text((96,8),scene['title'],font=f(28,True),fill='#F6E5C9');d.text((1410,14),'界面演示 · 虚构数据',font=f(19),fill='#B7C4B6');d.text((96,1037),scene['sub'],font=f(25),fill='#FFF5E5')
 if scene['name']=='outro':
  d.rounded_rectangle((300,855,1620,988),radius=12,fill='#273D35');d.text((335,874),'实验功能提示',font=f(24,True),fill='#E7C796');d.text((335,915),'邮件读取存在客户端兼容性和账号处罚风险，不保证账号安全。',font=f(25),fill='#FFF4E4')
 path=out/('overlay-'+str(i)+'.png');im.save(path);inputs+=['-loop','1','-framerate','1','-i',str(path)]
 end=scene['end'] if i<len(scenes)-1 else duration+1
 filters.append(f"[{previous}][{i+1}:v]overlay=0:0:shortest=1:enable='between(t,{scene['start']:.3f},{end:.3f})'[v{i}]");previous='v'+str(i)
music=ROOT/'releases/media-v9.54/original-ambient.wav';inputs+=['-stream_loop','-1','-i',str(music)];audio_index=len(scenes)+1
filters.append(f'[{audio_index}:a]volume=0.65,afade=t=in:st=0:d=2,afade=t=out:st={max(0,duration-3):.3f}:d=3[a]')
video=out/'僵尸痒痒鼠-软件主要功能演示-B站横屏.mp4'
cmd=[ffmpeg,'-y','-hide_banner','-filter_complex_threads','2',*inputs,'-filter_complex',';'.join(filters),'-map',f'[{previous}]','-map','[a]','-t',str(duration),'-r','25','-c:v','libx264','-preset','veryfast','-crf','19','-pix_fmt','yuv420p','-c:a','aac','-b:a','128k','-movflags','+faststart','-threads','2',str(video)]
print('Rendering full feature demo, seconds:',round(duration,1),flush=True)
with (out/'render.log').open('wb') as log:subprocess.run(cmd,stdout=log,stderr=log,check=True)
def ts(t):
 ms=round(t*1000);return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
(out/'功能演示字幕.srt').write_text('\n\n'.join(f"{i+1}\n{ts(s['start'])} --> {ts(s['end'])}\n{s['title']}\n{s['sub']}" for i,s in enumerate(scenes))+'\n','utf-8-sig')
text='''标题：我做了个阴阳师桌面工具：多开管理、窗口排列、道馆记账一处搞定

僵尸痒痒鼠主要功能演示，作者：昔乃。
角色分组与多视图管理、独立启动方案、统一排列已打开窗口、道馆资源记录和周报/月报导出。

下载和源码：https://github.com/Xirrry/JiangshiYys
思路启发于平安志：https://member.xlhome.de5.net

视频使用真实软件界面、虚构角色与奖励，启动和排列接口采用演示夹具，不含真实账号、代理信息或游戏实战录屏。
邮件读取会向游戏进程加载临时组件，存在客户端兼容性与账号处罚风险，不保证安全；IP代理和设备功能也为实验性质。
升级前请备份data。背景音乐为自行合成，不含第三方音乐采样。无配音，含字幕。

标签：阴阳师、个人开发、桌面软件、多开管理、效率工具
'''
(out/'B站发布文案.txt').write_text(text,'utf-8');(out/'成片信息.json').write_text(json.dumps({'width':1920,'height':1080,'fps':25,'duration':duration,'video':str(video),'voiceover':False,'music':'original synthetic ambient'},ensure_ascii=False,indent=2),'utf-8')
print(str(video),flush=True)
