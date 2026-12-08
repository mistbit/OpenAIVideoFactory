async page => {
  const spec = SPEC;
  await page.setViewportSize({ width: 1100, height: 720 });
  // The saved response keeps the edition's exact text and order throughout this run.
  await page.route('**/*', route => route.request().url().startsWith('file:') ? route.continue() : route.abort());
  await page.goto(spec.snapshot, {waitUntil:'domcontentloaded'});
  await page.addStyleTag({content:'body{font:22px/1.65 system-ui;color:#17191c;background:#fff}li{max-width:880px}li img,li svg{display:none}'});
  const matches = await page.evaluate(() => {
    const all=[];
    for (const h of document.querySelectorAll('h3[id]')) {
      for(let node=h.nextElementSibling; node && !/^H[123]$/.test(node.tagName); node=node.nextElementSibling) {
        if(!['OL','UL'].includes(node.tagName)) continue;
        for(const el of node.children) {
          if(el.tagName!=='LI') continue;
          el.dataset.issueRow=String(all.length);
          all.push(el.innerText.trim());
        }
      }
    }
    return all;
  });
  if(matches.length!==spec.items.length) throw Error('日报条目数和截图定位不一致 '+matches.length);
  const result=new Array(matches.length);
  for(let i=0;i<matches.length;i++) {
    const story=spec.items[i];
    if(!matches[i].includes(story.topic)) throw Error('条目标题与网页不同 '+story.id);
    await page.locator('[data-issue-row="'+i+'"]').screenshot({path:story.fallback,animations:'disabled',timeout:6000});
    result[i]={id:story.id, type:spec.issue?'日报转述':'资讯摘要',url:spec.issue||story.url,file:story.fallback,excerpt:matches[i]};
  }
  let next=0;
  const skipHosts = Array.isArray(spec.skipHosts) ? spec.skipHosts : ['weixin.sogou.com'];
  const navTimeout = Number(spec.timeoutMs) > 0 ? Number(spec.timeoutMs) : 12000;
  const isSkippedHost = (host) => skipHosts.some((h) => host === h || host.endsWith('.' + h));
  const worker=async()=>{
    const ctx=await page.context().browser().newContext({
      viewport:{width:1040,height:780},
      deviceScaleFactor:2,
      userAgent:'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
    }).catch(()=>null);
    const source=ctx ? await ctx.newPage() : await page.context().newPage();
    try {
      if(!ctx) await source.setViewportSize({width:1040,height:780});
      while(next<matches.length) {
        const i=next++, story=spec.items[i], parsed=new URL(story.url);
        const post=parsed.hostname==='x.com' && parsed.pathname.match(/\/status\/(\d+)/);
        if(story.url===spec.issue || isSkippedHost(parsed.hostname)) continue;
        const paper=parsed.hostname==='arxiv.org';
        const weixin=parsed.hostname==='mp.weixin.qq.com';
        const target=post?'https://platform.twitter.com/embed/Tweet.html?id='+post[1]:story.url;
        try {
          const resp=await source.goto(target,{waitUntil:'domcontentloaded',timeout:navTimeout});
          if(!resp || !resp.ok()) throw Error('来源 HTTP '+resp?.status());
          if (weixin) {
            await source.evaluate(() => {
              for (const img of document.querySelectorAll('#js_content img[data-src]')) {
                if (!img.getAttribute('src')) img.setAttribute('src', img.getAttribute('data-src'));
              }
            }).catch(() => {});
          }
          const bodySel = weixin
            ? '#js_content p:visible, #js_content section:visible'
            : 'article p:visible,main article p:visible,#js_content p:visible,#paragraph p:visible,.post_content p:visible,.entry-content p:visible,main p:visible';
          const candLoc = source.locator(bodySel).filter({hasText:/.{60}|[\u4e00-\u9fff].{24,}/});
          let el=post?source.locator('[data-testid="tweetText"]:visible').first()
            :paper?source.locator('blockquote.abstract:visible').first()
            :candLoc.first();
          await el.waitFor({timeout:6500});
          if (!post && !paper) {
            // Skip pure media dateline boilerplate ("IT之家 12 月 6 日消息...") when a richer 2nd paragraph exists.
            const firstTxt = ((await el.innerText().catch(() => '')) || '').trim();
            if (/^(?:IT之家|量子位|机器之心|快科技).{0,18}消息/.test(firstTxt) && firstTxt.length < 95) {
              const second = candLoc.nth(1);
              if (await second.count().catch(() => 0)) {
                const secTxt = ((await second.innerText().catch(() => '')) || '').trim();
                if (secTxt.length >= 32) el = second;
              }
            }
          }
          if (!post) {
            // Hide fixed cookie/consent overlays so evidence paragraphs are clean.
            await source.evaluate(() => {
              for (const node of document.querySelectorAll('[id*="cookie" i],[class*="cookie" i],[id*="consent" i],[class*="consent" i],[id*="onetrust" i],[class*="gdpr" i]')) {
                const st = getComputedStyle(node);
                if (st.position === 'fixed' || st.position === 'sticky') {
                  node.style.display = 'none';
                }
              }
            }).catch(() => {});
          } else {
            await source.evaluate(() => {
              for (const node of document.querySelectorAll('a, button, span')) {
                const t = (node.textContent || '').trim();
                if (/^(Show more|Read more|查看更多|展开全文)$/i.test(t) && node.children.length === 0) {
                  node.style.display = 'none';
                }
              }
            }).catch(() => {});
          }
          let txt=(await el.innerText()).trim();
          let citedPost=null;
          if(post && txt.length<165) {
            // Short quote posts often carry the announcement in the embedded original.
            try {
              const info=await source.request.get('https://cdn.syndication.twimg.com/tweet-result',{
                params:{id:post[1],lang:'en',token:'0'},timeout:5000});
              const quote=(await info.json()).quoted_tweet;
              if(quote && /^\d+$/.test(quote.id_str) && quote.text.length>txt.length) {
                const embedded=await page.context().newPage();
                try {
                  await embedded.goto('https://platform.twitter.com/embed/Tweet.html?id='+quote.id_str,{waitUntil:'domcontentloaded',timeout:12000});
                  const quoted=embedded.locator('[data-testid="tweetText"]:visible').first();
                  const text=(await quoted.innerText({timeout:5000})).trim();
                  if(text.length>txt.length) {
                    await quoted.screenshot({path:story.original,animations:'disabled',timeout:5000});
                    citedPost={id:story.id,type:'X 引用的原帖',url:embedded.url(),linked_from:story.url,file:story.original,excerpt:text};
                  }
                } finally {await embedded.close();}
              }
            } catch {}
          }
          if(citedPost) {result[i]=citedPost;continue;}
          if(txt.length<12 || /enable javascript|verify you are human|consent to|cookies to continue|验证后继续/i.test(txt)) throw Error('正文不可读');
          await el.scrollIntoViewIfNeeded().catch(()=>{});
          const bounds=await el.boundingBox();
          if(!bounds || bounds.width<160 || bounds.height>1800) throw Error('正文截图尺寸异常');
          if(!post && bounds.height<=690) {
            const x=Math.max(0,bounds.x-10), y=Math.max(0,bounds.y-8);
            const w=Math.min(1000-x,bounds.width+20), h=Math.min(740-y,bounds.height+16);
            if (w >= 120 && h >= 40) {
              await source.screenshot({path:story.original,clip:{x,y,width:w,height:h},animations:'disabled',timeout:8000});
            } else {
              await el.screenshot({path:story.original,animations:'disabled',timeout:8000});
            }
          } else {
            await el.screenshot({path:story.original,animations:'disabled',timeout:8000});
          }
          result[i]={id:story.id,type:post?'X 原帖':paper?'论文摘要':'引用页正文',url:source.url(),file:story.original,excerpt:txt};
        } catch(err) {result[i].detail=String(err).split('\n')[0].slice(0,180);}
      }
    } finally {
      await source.close().catch(()=>{});
      if(ctx) await ctx.close().catch(()=>{});
    }
  };
  await Promise.all([worker(),worker(),worker()]);
  return result;
}
