"""Склеивает последние N снимков экрана в одну картинку shots/view.png. Восстановлено из переписки."""
import glob, os, sys
from PIL import Image
n = int(sys.argv[1])
fs = sorted(glob.glob('shots/Screenshot_*'), key=os.path.basename)[-n:]
ims = [Image.open(f).convert('RGB').resize((540, 1200)) for f in fs]
m = Image.new('RGB', (550 * len(ims) - 10, 1200), 'white')
for i, im in enumerate(ims):
    m.paste(im, (550 * i, 0))
m.save('shots/view.png')
print('view:', [os.path.basename(f)[22:34] for f in fs])
