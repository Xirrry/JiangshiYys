const fs=require('fs'),path=require('path');
const {chromium,expect}=require('@playwright/test');
const ROOT=path.resolve(__dirname,'..'),latest=JSON.parse(fs.readFileSync(path.join(ROOT,'experiments/latest-xiajian-mail.json'),'utf8'));
const sample=JSON.parse(fs.readFileSync(path.join(latest.path,'normalized-sample.json'),'utf8'));
const rows=sample.dojo_mails.filter(r=>[622502,622503].includes(r.type)).map((r,i)=>({...r,uid:'fixture-'+i,scope:'fixture',role_id:'fixture-role',label:'演示角色',date:'2026-11-21',item_meta:sample.item_meta,item_names:sample.item_names}));
rows[0].items=[...rows[0].items,[411,1]];rows[0].item_names={...rows[0].item_names,411:'御行达摩'};
rows.push({...rows[0],uid:'dojo',type:400179,reason:'gym2_attack',items:[[490001,5]]});
const roles=[{id:'fixture-role',label:'演示角色',server:'测试区',selected:true,active:true}];
const out=path.join(ROOT,'test-results','xiajian-ui-'+Date.now());fs.mkdirSync(out,{recursive:true});
(async()=>{const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});try{
const page=await browser.newPage({viewport:{width:1466,height:974}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.addInitScript(({rows,roles})=>{localStorage.setItem('dojo-item-sort','quantity-desc');window.pywebview={api:{snapshot:async()=>({config:{game:'fixture',accounts:[],pending:[],layout_plans:{},window_profiles:{}},states:{},screens:[{id:'fixture',work:[0,0,1920,1080],primary:true}],logs:[],proxies:[],proxy_engine:{routes:{}},launches:{},updates:{phase:'idle'},source_root:'fixture'}),command:async a=>({ok:true,data:a==='detect_game'?{current_valid:true,candidates:[]}:a==='preview'?{rects:{},work:[0,0,1920,1080],frame:[0,0]}:{}}),update:async()=>({ok:true,data:{phase:'idle'}}),blue_mail:async a=>({ok:true,data:a==='archives'?{revision:1,roles}:a==='records'?rows:[]}),blue_export:async p=>{window.saved=p;return {ok:true,data:{cancelled:false}}}}};},{rows,roles});
await page.goto('http://127.0.0.1:5194/');await page.getByRole('button',{name:'资源记录',exact:true}).click();const dojo=page.locator('.dojo-page');
await dojo.getByLabel('奖励来源').selectOption('xiajian');await expect(dojo.locator('.dojo-day-card')).toHaveCount(1);
await expect(dojo.locator('.dojo-day-card')).toContainText('6星御魂');
const dayCard=dojo.locator('.dojo-day-card').first();
await expect(dayCard.locator('.dojo-day-group>h3')).toHaveText(['御魂资源','式神养成资源','式神获取资源','结界卡资源','货币资源','其他资源']);
const growthCells=dayCard.locator('[data-resource-type="growth"] .dojo-day-resources>div');
await expect(growthCells.nth(0)).toContainText('御行达摩');await expect(growthCells.nth(1)).toContainText('御行达摩(碎片)');
await expect(dayCard.locator('[data-resource-type="summon"] .dojo-day-resources>div').first()).toContainText('神秘的符咒');
const soulCells=dayCard.locator('[data-resource-type="soul"] .dojo-day-resources>div');
await expect(soulCells).toHaveText([/大蛇的逆鳞/,/6星御魂/,/5星御魂/,/4星御魂/,/六星青吉鬼/,/五星青吉鬼/,/四星青吉鬼/]);
const growthNames=await growthCells.allTextContents();const bookIndex=growthNames.findIndex(s=>s.includes('经验手札'));expect(bookIndex).toBe(growthNames.length-1);
const groupsStable=await page.evaluate(async()=>{const m=await import('/src/dojo/resource-presentation.js');const soul=[900197,-1004,900217,900199,-1005,900198,-1006].map((id,i)=>({id,n:1000-i}));const growth=[{id:1003120,name:'经验手札·小',n:999},{id:434121,name:'奉为达摩(碎片)',n:500},{id:412,name:'契约书·奉为达摩',n:1},{id:434111,name:'御行达摩(碎片)',n:1},{id:411,name:'御行达摩',n:1},{id:1003123,name:'经验手札·极',n:1},{id:1003121,name:'经验手札·中',n:50},{id:1003122,name:'经验手札·大',n:5}];return ['common','name','quantity-desc','quantity-asc'].every(mode=>JSON.stringify([...soul].sort((a,b)=>m.compareResources(a,b,mode)).map(x=>x.id))===JSON.stringify([900217,-1006,-1005,-1004,900199,900198,900197])&&JSON.stringify([...growth].sort((a,b)=>m.compareResources(a,b,mode)).map(x=>x.id))===JSON.stringify([411,434111,412,434121,1003123,1003122,1003121,1003120]))});expect(groupsStable).toBe(true);

await expect(dayCard.locator('[data-resource-type="currency"] .dojo-day-resources>div').first()).toContainText('金币');
expect(await growthCells.nth(0).evaluate(el=>getComputedStyle(el).color)).toBe('rgb(166, 119, 22)');expect(await growthCells.nth(1).evaluate(el=>getComputedStyle(el).color)).toBe('rgb(153, 103, 141)');
await expect(page.locator('select[aria-label*="物品排序"]')).toHaveCount(0);expect(await page.evaluate(()=>localStorage.getItem('dojo-item-sort'))).toBe('quantity-desc');

await expect.poll(()=>dojo.locator('.dojo-day-card img').evaluateAll(images=>images.length>=20&&images.every(im=>im.complete&&im.naturalWidth>0))).toBe(true);
const icons=await page.evaluate(async()=>{const m=await import('/src/dojo/icons.js');return {soul:m.resourceIcon(-1006),daruma:m.resourceIcon(434111),book:m.resourceIconIsPlaceholder(1003120),unknown:m.resourceIconIsPlaceholder(123456789),unknownUrl:m.resourceIcon(123456789)}});expect(icons.soul).toBeTruthy();expect(icons.daruma).toBeTruthy();expect(icons.book).toBe(false);expect(icons.unknown).toBe(true);expect(icons.unknownUrl).toBeTruthy();
const extraCatalog=JSON.parse(fs.readFileSync(path.join(ROOT,'experiments/resource-icon-cutouts/card-scale-catalog.json'),'utf8'));
const extraIds=[...Object.keys(extraCatalog.DATA_JJCARD).map(Number),900216,900217,900248,200431,200432,200433,200434,200435,200436,-1004,-1005,-1006];
const extraIcons=await page.evaluate(async ids=>{const m=await import('/src/dojo/icons.js');return Promise.all(ids.map(id=>new Promise(resolve=>{const image=new Image();image.onload=()=>resolve(!m.resourceIconIsPlaceholder(id)&&image.naturalWidth>0);image.onerror=()=>resolve(false);image.src=m.resourceIcon(id)})))},extraIds);expect(extraIcons.every(Boolean)).toBe(true);

await expect(dojo.locator('.dojo-day-card')).toContainText('130,000');
const typeFilter=dojo.getByLabel('资源类型',{exact:true});
for(const [type,include,exclude] of [['soul','4星御魂','金币'],['growth','经验手札','神秘的符咒'],['summon','神秘的符咒','御行达摩'],['realm','孟婆汤','金币'],['currency','金币','御魂'],['other','式神挑战券','金币']]){
 await typeFilter.selectOption(type);const card=dojo.locator('.dojo-day-card');await expect(card).toContainText(include);await expect(card).not.toContainText(exclude);
}
await typeFilter.selectOption('soul');await dojo.locator('.dojo-day-card').getByRole('button',{name:'邮件明细',exact:true}).click();const soulDialog=page.getByRole('dialog',{name:'当日奖励资源'});await expect(soulDialog).toContainText('4星御魂');await expect(soulDialog).not.toContainText('金币');await soulDialog.getByRole('button',{name:'关闭',exact:true}).click();
await typeFilter.selectOption('all');expect(await page.evaluate(()=>localStorage.getItem('dojo-item-sort'))).toBe('quantity-desc');

await dojo.locator('.dojo-day-card').getByRole('button',{name:'邮件明细',exact:true}).click();const detail=page.getByRole('dialog',{name:'当日奖励资源'});
await expect(detail.locator('.reward-mail-card')).toHaveCount(2);await expect(detail).toContainText('狭间暗域·阵眼奖励');await expect(detail).toContainText('狭间暗域·战斗奖励');await expect(detail).toContainText('4星御魂');expect(await detail.locator('.reward-mail-chip.mystery-amulet').first().evaluate(el=>getComputedStyle(el).color)).toBe('rgb(128, 80, 172)');await detail.screenshot({path:path.join(out,'mail-details-popup.png')});await detail.getByRole('button',{name:'关闭',exact:true}).click();
await dojo.getByLabel('奖励来源').selectOption('dojo');await expect(dojo.locator('.dojo-day-card')).not.toContainText('御魂');
await dojo.getByLabel('奖励来源').selectOption('xiajian');await dojo.getByRole('button',{name:'统计',exact:true}).click();await expect(dojo.locator('.dojo-stats-resources')).toContainText('6星御魂');await expect(dojo.locator('.dojo-stats-metrics')).toContainText('2');
await typeFilter.selectOption('growth');await expect(dojo.locator('.dojo-stats-resources')).toContainText('御行达摩');await expect(dojo.locator('.dojo-stats-resources')).not.toContainText('金币');await typeFilter.selectOption('all');

await dojo.getByRole('button',{name:'月历',exact:true}).click();await dojo.getByLabel('产出月份').fill('2026-11');await dojo.locator('[data-date="2026-11-21"]').click();await expect(detail.locator('.reward-mail-card')).toHaveCount(2);await detail.getByRole('button',{name:'关闭',exact:true}).click();
await dojo.getByRole('button',{name:'邮件明细',exact:true}).click();
await expect(dojo.locator('.reward-mail-card')).toHaveCount(2);await expect(dojo.locator('.reward-mail-toggle').first()).toHaveAttribute('aria-expanded','false');
await page.screenshot({path:path.join(out,'mail-details-list.png')});await dojo.locator('.reward-mail-toggle').first().click();await expect(dojo.locator('.reward-mail-toggle').first()).toHaveAttribute('aria-expanded','true');await expect(dojo.locator('.reward-mail-card').first().locator('.reward-mail-group')).not.toHaveCount(0);
await dojo.getByRole('button',{name:'角色日报',exact:true}).click();await page.screenshot({path:path.join(out,'xiajian-daily.png')});
await dojo.getByRole('button',{name:'周报 / 月报',exact:true}).click();const report=page.getByRole('dialog',{name:'导出资源周报月报'});await report.getByLabel('报表周日期').fill('2026-11-21');await report.getByRole('checkbox').check();await expect(report.getByRole('button',{name:'下载完整长图'})).toBeEnabled();await report.getByRole('button',{name:'下载完整长图'}).click();await expect.poll(()=>page.evaluate(()=>Boolean(window.saved))).toBe(true);const saved=await page.evaluate(()=>window.saved);fs.writeFileSync(path.join(out,'xiajian-week.png'),Buffer.from(saved.content,'base64'));
expect(saved.filename).toContain('资源周报');expect(errors).toEqual([]);console.log('PASS: real reward fixture, source isolation, star-only soul counts in diary/detail/calendar/stats and complete weekly PNG. '+out);
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exitCode=1});
