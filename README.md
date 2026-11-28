# Velvet Crumbs website

## Run it

```
python3 server.py 5391
```

Open http://localhost:5391 for the shop and http://localhost:5391/owner.html for the owner panel.

Only Python 3.9 or newer is needed. No other packages are required.

## Owner sign-in

On first start, the server creates a random owner password and saves it in `OWNER-PASSWORD.txt`. Sign in with that password, change it under **Password**, and the file is deleted automatically.

The owner panel controls:

- **Pause orders.** Shows a banner with your message across the top of the site and switches off the send buttons.
- **Delivery.** Delivery is free from the threshold (default 24,99 €, checked after any coupon). Below it, the delivery fee is added (default 5,00 €). Pick-up is always free.
- **Coupons.** Each coupon has a code, a percentage off the total, and an on/off switch.

Settings are saved in `data/settings.json` and the password hash in `data/owner.json`. Neither file is ever served to visitors.

## Hosting

The pause and coupon features need `server.py` running, so a plain static host (Netlify, GitHub Pages) is not enough. Use any host that runs Python, such as a small VPS, Render or Railway, behind HTTPS.

`velvet-crumbs-standalone.html` is a single-file preview for viewing anywhere. It has no server, so the pause banner and coupons are inactive in it.

## "Inside every cookie" scroll section

As the visitor scrolls, the section plays a sequence of frames stored in `seq/`. The current frames are built from the shop photos.

To use a real video instead:

1. Film 4–8 seconds of a cookie being pulled apart. Hold the phone steady, use a plain background, and keep the cookie in the middle of the frame (the video is cropped to a square).
2. Run this, with the name of your video file:
   ```
   python3 tools/make-sequence.py --video clip.mov
   ```
   This needs `ffmpeg` and Pillow.
3. Rebuild the single-file preview:
   ```
   python3 tools/build-standalone.py
   ```

To go back to the photo version, run `python3 tools/make-sequence.py --photos`.
