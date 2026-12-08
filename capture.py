"""Capture real first-party article pages and their cited paragraphs with Playwright CLI."""

import hashlib
import json
import shutil
import subprocess
import tempfile
import uuid
from datetime import datetime
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from PIL import Image

from editorial import Brief, save_json

CAPTURE = r"""async page => {
  const spec = SPEC;
  await page.setViewportSize({width: 1180, height: 710});
  const address = new URL(spec.url);
  const post = address.hostname === 'x.com' && address.pathname.match(/^\/[\w]+\/status\/(\d+)\/?$/);
  const url=post ? 'https://platform.twitter.com/embed/Tweet.html?id='+post[1] : spec.url;
  let response;
  try { response=await page.goto(url,{waitUntil:'commit',timeout:24000}); }
  catch { response=await page.goto(url,{waitUntil:'commit',timeout:30000}); }
  if (!response || !response.ok()) throw Error('原文 HTTP ' + response?.status());
  for (const wording of [/^Reject all$/i,/^Decline all$/i,/^Got it$/i]) {
    const b=page.getByRole('button',{name:wording}).first();
    if (await b.isVisible()) await b.click({timeout:2500}).catch(()=>{});
  }
  const title=page.locator(post ? 'article:visible' : 'h1:visible').first();
  await title.waitFor({timeout:15000});
  const ready = () => page.evaluate(() => Promise.race([document.fonts.ready,new Promise(r=>setTimeout(r,2300))]));
  const position = async (node, top) => {
    await node.evaluate((el,top)=>window.scrollTo({top:window.scrollY+el.getBoundingClientRect().top-top,behavior:'instant'}),top);
    await page.waitForTimeout(650);
  };
  await ready();
  let p;
  if (spec.text) {
    p=page.locator(post ? '[data-testid=tweetText]' : 'p:visible,li:visible').filter({hasText:spec.text}).last();
  } else if (post) {
    p=page.locator('[data-testid=tweetText]:visible').first();
  } else {
    p=page.locator('article p:visible,main p:visible').filter({hasText:/.{100}/}).first();
  }
  await p.waitFor({timeout:14000});
  await position(p,180);
  await page.screenshot({path:spec.context,animations:'disabled'});
  await p.screenshot({path:spec.detail,animations:'disabled'});
  if (spec.terms.length) {
    const found = await p.evaluate((el,terms)=>{
      const walker=document.createTreeWalker(el,NodeFilter.SHOW_TEXT), nodes=[];
      while(walker.nextNode()) nodes.push(walker.currentNode);
      const text=nodes.map(n=>n.textContent).join(''), ranges=[];
      for(const term of terms){
        const start=text.toLowerCase().indexOf(term.toLowerCase());
        if(start<0) return false;
        const end=start+term.length, range=new Range(); let offset=0;
        for(const n of nodes){
          const next=offset+n.length;
          if(offset<=start&&start<next) range.setStart(n,start-offset);
          if(offset<end&&end<=next){range.setEnd(n,end-offset);break;}
          offset=next;
        }
        ranges.push(range);
      }
      CSS.highlights.set('newsproof',new Highlight(...ranges));
      return true;
    },spec.terms);
    if (!found) throw Error('所选佐证文字没有匹配到原文');
    await page.addStyleTag({content:'::highlight(newsproof) {background-color: #ffdf70; color:#171717;}'});
    await p.screenshot({path:spec.marked,animations:'disabled'});
  }
  if (spec.terms.length) await page.evaluate(() => CSS.highlights.delete('newsproof'));
  await position(title,160);
  if (post) await title.screenshot({path:spec.head,animations:'disabled'});
  else await page.screenshot({path:spec.head,animations:'disabled'});
  return {heading:await title.innerText(), url:page.url()};
}"""


def capture(brief_path, output, work):
    brief = Brief.model_validate_json(brief_path.read_bytes())
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    installed_cli = shutil.which("playwright-cli")
    cli = [installed_cli] if installed_cli else [
        "npx",
        "--yes",
        "--package",
        "@playwright/cli",
        "playwright-cli",
    ]
    cli.append("--session=news-" + uuid.uuid4().hex[:9])
    from hexmedia import playwright_env
    from media_utils import detect_browser

    pw_env = playwright_env(cwd=work)
    _, pw_browser, _ = detect_browser()

    def run(*args):
        done = subprocess.run(
            [*cli, *args],
            cwd=work,
            env=pw_env,
            text=True,
            capture_output=True,
            timeout=110,
            check=False,
        )
        if done.returncode or "### Error" in done.stdout:
            raise RuntimeError((done.stdout + done.stderr)[-1600:])

    collected = []
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        temp = Path(tmp).resolve()
        try:
            run("open", "about:blank", "--browser", pw_browser)
            for i, story in enumerate(brief.stories, 1):
                spec = dict(
                    url=str(story.url),
                    text=story.evidence_text,
                    terms=story.evidence_terms,
                )
                for k in ("head", "detail", "context"):
                    spec[k] = str(temp / f"{i:02}-{k}.png")
                spec["marked"] = str(temp / f"{i:02}-marked.png")
                script = temp / "capture.cjs"
                script.write_text(
                    CAPTURE.replace("SPEC", json.dumps(spec, ensure_ascii=False))
                )
                run("run-code", "--filename", str(script))
                if story.evidence_terms:
                    path = Path(spec["marked"])
                    with Image.open(path) as im:
                        rgb = np.asarray(im.convert("RGB")).astype(int)
                        mask = np.max(abs(rgb - [255, 223, 112]), axis=2) < 10
                        ys, xs = np.where(mask)
                        if not len(ys):
                            raise ValueError(f"{story.source} 高亮没有出现在截图中")
                        crop = im.crop(
                            (
                                0,
                                max(0, int(ys.min()) - 50),
                                im.width,
                                min(im.height, int(ys.max()) + 55),
                            )
                        )
                    crop.save(path)
                if not all(
                    Path(spec[k]).stat().st_size > 1200
                    for k in ("head", "detail", "context")
                ):
                    raise ValueError(f"{story.source} 截图为空")
                record = {
                    "source": story.source,
                    "url": str(story.url),
                    "feed": str(story.feed_url or ""),
                    "published_at": story.published_at.isoformat()
                    if story.published_at
                    else None,
                    "captured_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(
                        timespec="seconds"
                    ),
                    "excerpt_locator": story.evidence_text,
                }
                for k in (
                    ("head", "detail", "context", "marked")
                    if story.evidence_terms
                    else ("head", "detail", "context")
                ):
                    img = Path(spec[k])
                    record[k] = {
                        "file": img.name,
                        "sha256": hashlib.sha256(img.read_bytes()).hexdigest(),
                    }
                if story.supporting_text:
                    if not story.related_urls:
                        raise ValueError(f"{story.source} 补充原文缺少网址")
                    aux = temp / f"{i:02}-supporting.png"
                    with tempfile.TemporaryDirectory(dir=temp) as scratch:
                        extra = dict(url=str(story.related_urls[0]), text=story.supporting_text,
                                     terms=[], head=str(Path(scratch)/"head.png"),
                                     context=str(Path(scratch)/"context.png"), detail=str(aux))
                        script.write_text(CAPTURE.replace("SPEC", json.dumps(extra, ensure_ascii=False)))
                        run("run-code", "--filename", str(script))
                    record["supporting"] = dict(file=aux.name, url=extra["url"], sha256=hashlib.sha256(aux.read_bytes()).hexdigest())
                    story.supporting_image = aux.name
                collected.append(record)
                story.image = Path(spec["head"]).name
                story.evidence_image = Path(
                    spec["marked" if story.evidence_terms else "detail"]
                ).name
                story.image_credit = f"{story.source} 原文浏览器截图"
                print(f"已截取 {story.source} 标题、正文和上下文", flush=True)
        finally:
            subprocess.run(
                [*cli, "close"], cwd=work, env=pw_env, capture_output=True, timeout=20, check=False
            )
        for img in temp.glob("*.png"):
            shutil.copy2(img, output.parent / img.name)
    save_json(
        output.parent / "evidence.json", {"date": str(brief.date), "sources": collected}
    )
    save_json(output, brief.model_dump(mode="json"))


def export_sources(brief, root, destination):
    """Archive raw proof, annotated stills, article links and feed timestamps together."""
    manifest = root / "evidence.json"
    if not manifest.exists():
        manifest = root / "evidence" / "evidence.json"
    if not manifest.exists():
        return
    data = json.loads(manifest.read_text())
    if [str(s.url) for s in brief.stories] != [r["url"] for r in data["sources"]]:
        return
    folder = destination / "evidence"
    folder.mkdir(exist_ok=True)
    sections = []
    for story, r in zip(brief.stories, data["sources"], strict=True):
        for key in ("head", "detail", "context", "marked", "supporting"):
            if key not in r:
                continue
            name = Path(r[key]["file"]).name
            src = manifest.parent / name
            if hashlib.sha256(src.read_bytes()).hexdigest() != r[key]["sha256"]:
                raise ValueError(f"{story.source} 截图校验失败")
            shutil.copyfile(src, folder / name)

        def url(key, rec=r):
            return "evidence/" + escape(Path(rec[key]["file"]).name, quote=True)

        when = (
            story.published_at.astimezone(ZoneInfo("Asia/Shanghai")).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
            if story.published_at
            else ""
        )
        related = "".join(f'<p><a href="{escape(str(link), quote=True)}">补充官方资料 · {escape(link.host)}</a></p>' for link in story.related_urls)
        related += "".join(f'<p><a href="{escape(str(link), quote=True)}">同一事件的来源 · {escape(link.host)}</a></p>' for link in story.event_urls)
        if "supporting" in r:
            related += f'<a href="{url("supporting")}"><img src="{url("supporting")}" alt="补充资料原文截图"></a>'
        sections.append(
            f"<article><p>{escape(story.source)} · 北京时间 {when}</p><h2>{escape(story.topic)}</h2>"
            f'<p><a href="{escape(str(story.url), quote=True)}">发布原文</a>　<a href="{escape(str(story.feed_url), quote=True)}">公告时间依据</a>　'
            f'<a href="{url("context")}">查看段落上下文</a></p><a href="{url("head")}"><img src="{url("head")}" alt="原文标题截图"></a>'
            f'<h3>原文段落</h3><a href="{url("detail")}"><img src="{url("detail")}" alt="关键段落原始截图"></a>{related}</article>'
        )
    shutil.copyfile(manifest, folder / "evidence.json")
    (destination / "sources.html").write_text(
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>AI 日报 · 新闻出处</title><style>body{max-width:880px;margin:auto;padding:48px 24px;font:18px/1.65 system-ui;color:#17181a}article{border-top:1px solid #ddd;padding:24px 0}img{max-width:100%;height:auto;border:1px solid #eee}a{color:#264da9}h1,h2{line-height:1.3}</style>"
        f"<h1>{brief.date} AI 日报 · 新闻出处</h1><p>{escape(brief.date_basis)} 以下为未标注的浏览器原始截图，点击可查看原图。</p>"
        + "".join(sections)
        + "</html>",
        encoding="utf-8",
    )
