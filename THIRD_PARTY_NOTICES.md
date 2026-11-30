# Third-party notices

## aiokevoplus / pykevoplus

`custom_components/kevo_plus/api.py` is a rewrite of the
[aiokevoplus](https://pypi.org/project/aiokevoplus/) library (maintained by
Dominick Meglio as [dcmeglio/pykevoplus](https://github.com/dcmeglio/pykevoplus),
originally pykevoplus by cseelye). It keeps that library's UniKey endpoints and
client constants, login flow, device certificate format and websocket signing,
which are used under the following license:

```
MIT License

Copyright (c) 2016 cseelye

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Original integration

This repository is a fork of
[dcmeglio/home-assistant-kevo](https://github.com/dcmeglio/home-assistant-kevo).
Version 2.0 rewrote the integration; earlier versions in this repository's
history are dcmeglio's work, which was published without a license.
