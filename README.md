# My Website

The second iteration of my personal website employs a brutalist, utility-focused design with minimal network overhead. Designed to keep payload sizes under 250KiB per page on 1080p viewports, it serves as my own curated hub for my general online presence.

## Features

### Brutal Minimalism

Harsh color contrasts, uppercase titles, and simple layouts sell the "brutalist" look while keeping information easy to locate and parse.

### No JavaScript

Completely static, simple, and wholesome.

### Responsive Design

Media queries tailor each page for most devices.

### Performance-First

Every image is programmatically re-scaled and re-encoded with low, medium, high, and ultra AVIF versions and WebP fallbacks—automated by a LLM-made bash script. Fonts are inlined, and a build script embeds the CSS in the HTML file to decrease RTTs to just 2 round trips per page load. This has proved to decrease load times to just 50 milliseconds or less on most pages with a fast connection.

## License

All code is licensed under [GNU AGPLv3](file:///home/nick/projects/website/LICENSE).

Written articles, project documentation and media are licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).

