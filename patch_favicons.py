#!/usr/bin/env python3
"""Idempotent: replace favicon/icon/apple-touch-icon/manifest links in every page <head>."""
import re,glob,sys,os
# The <link> tags to install come from a file you pass on the command line
# (it used to be read from a hard-coded path outside the repo).
# Usage: python3 patch_favicons.py path/to/link-tags.html
if len(sys.argv)!=2 or not os.path.isfile(sys.argv[1]):
    sys.exit('usage: python3 patch_favicons.py LINK_TAGS_FILE\n'
             'LINK_TAGS_FILE is an HTML snippet with the favicon <link> tags to put in every page <head>'
             + ('' if len(sys.argv)!=2 else '\nfile not found: '+sys.argv[1]))
TAGS=open(sys.argv[1],encoding='utf-8').read().strip()
if '<link' not in TAGS:
    sys.exit('no <link> tags found in '+sys.argv[1]+'; nothing changed')
RX=re.compile(r'[ \t]*<link\b[^>]*\brel=["\'](?:shortcut icon|icon|apple-touch-icon|manifest|mask-icon)["\'][^>]*>\s*\n?',re.I)
changed=0;nohead=[]
for f in sorted(glob.glob('*.html')+glob.glob('*/*.html')):
    s=open(f,encoding='utf-8').read()
    m=re.search(r'<head[^>]*>',s,re.I)
    if not m: nohead.append(f); continue
    h_end=s.lower().find('</head>')
    head=s[m.end():h_end] if h_end!=-1 else None
    if head is None: nohead.append(f); continue
    newhead='\n'+TAGS+'\n'+RX.sub('',head).lstrip('\n')
    n=s[:m.end()]+newhead+s[h_end:]
    if n!=s: open(f,'w',encoding='utf-8').write(n); changed+=1
print('changed',changed,'nohead',nohead)
