#!/usr/bin/env bash
# Render every diagram in this directory to a dark and a light PNG.
#
# Each .mmd holds only the structure of one diagram. The theme (text colour,
# border colour, font, and the accent used for box headers) is prepended at
# render time from the two blocks below, and %%ACCENT%% in the source is
# substituted for whichever accent the variant needs. Keeping it that way means
# editing a diagram is one edit rather than two, and the dark and light versions
# cannot drift apart.
#
# Both variants exist because a GitHub reader's theme is their choice, not ours:
# white diagram text is invisible on the light theme and dark text vanishes on
# the dark one. The README embeds them through a <picture> element so the
# browser picks. Renders go to PNG rather than fenced ```mermaid blocks so the
# diagrams also show up anywhere that has no Mermaid renderer.
#
# Usage: docs/diagrams/render.sh [name ...]      (default: every *.mmd here)
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FONT='Avenir Next, Helvetica Neue, Arial, sans-serif'
SCALE=3

WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT

# Point Puppeteer at an already-installed browser so rendering doesn't pull a
# ~150MB Chromium down first. Falls back to letting Puppeteer resolve one.
CHROME=""
for candidate in \
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  "/Applications/Chromium.app/Contents/MacOS/Chromium" \
  "$(command -v google-chrome-stable 2>/dev/null || true)" \
  "$(command -v google-chrome 2>/dev/null || true)" \
  "$(command -v chromium 2>/dev/null || true)" \
  "$(command -v chromium-browser 2>/dev/null || true)"; do
  if [[ -n "${candidate}" && -x "${candidate}" ]]; then
    CHROME="${candidate}"
    break
  fi
done

if [[ -n "${CHROME}" ]]; then
  printf '{ "executablePath": "%s", "args": ["--no-sandbox"] }\n' "${CHROME}" \
    > "${WORK}/puppeteer.json"
else
  printf '{ "args": ["--no-sandbox"] }\n' > "${WORK}/puppeteer.json"
fi

# Mermaid sizes each box by measuring its text, so the font has to be set in the
# init config (below) as well as in CSS. Setting it only here would size the
# boxes with one font and draw them with another, clipping the labels.
#
# The cluster-label rule is not cosmetic. Subgraph titles are rendered inside a
# foreignObject whose colour ignores the themeVariables, so without this every
# subgraph draws its box and silently omits its title. That loses real
# information: "stages 1 to 5, all in parallel" is the point of the grouping.
write_css() {
  local variant="$1" text="$2"
  cat > "${WORK}/style-${variant}.css" <<EOF
.node text, .nodeLabel, .edgeLabel, .edgeLabel p, .label, span, text, foreignObject div {
  font-family: "Avenir Next", "Helvetica Neue", "Inter", Arial, sans-serif !important;
}
.cluster-label, .cluster-label span, .cluster-label p, .cluster-label .nodeLabel {
  color: ${text} !important;
  fill: ${text} !important;
}
EOF
}

theme_header() {
  local variant="$1" text border cluster accent
  case "${variant}" in
    dark) text="#ffffff"; border="#b0b0b0"; cluster="#6f6f6f"; accent="#7CC4FF" ;;
    light) text="#111111"; border="#333333"; cluster="#9a9a9a"; accent="#1F6FEB" ;;
    *) echo "unknown variant '${variant}'" >&2; return 1 ;;
  esac
  # clusterBorder has to be set explicitly. A transparent clusterBkg on its own
  # leaves subgraphs with no outline and no visible title, so every grouping in
  # the diagram silently disappears and the boxes just float. It is drawn
  # dimmer than the node borders so the grouping reads as background structure
  # rather than competing with the boxes themselves.
  cat <<EOF
%%{init: {"theme":"base", "fontFamily":"${FONT}", "themeVariables": {
  "primaryColor":"transparent", "primaryTextColor":"${text}", "primaryBorderColor":"${border}",
  "lineColor":"${border}", "textColor":"${text}",
  "fontFamily":"${FONT}",
  "edgeLabelBackground":"transparent", "tertiaryColor":"transparent",
  "clusterBkg":"transparent", "clusterBorder":"${cluster}",
  "actorBorder":"${border}", "actorTextColor":"${text}", "actorLineColor":"${cluster}",
  "signalColor":"${border}", "signalTextColor":"${text}",
  "noteBkgColor":"transparent", "noteTextColor":"${text}", "noteBorderColor":"${cluster}",
  "sequenceNumberColor":"${text}", "labelBoxBkgColor":"transparent",
  "labelBoxBorderColor":"${cluster}", "labelTextColor":"${text}",
  "loopTextColor":"${text}"
}}}%%
EOF
  echo "${accent}" > "${WORK}/accent"
  echo "${text}" > "${WORK}/text"
}

sources=()
if [[ $# -gt 0 ]]; then
  for name in "$@"; do
    sources+=("${DIR}/${name%.mmd}.mmd")
  done
else
  while IFS= read -r found; do
    sources+=("${found}")
  done < <(find "${DIR}" -maxdepth 1 -name '*.mmd' | sort)
fi

if [[ ${#sources[@]} -eq 0 ]]; then
  echo "no .mmd sources found in ${DIR}" >&2
  exit 1
fi

for source in "${sources[@]}"; do
  if [[ ! -f "${source}" ]]; then
    echo "missing source: ${source}" >&2
    exit 1
  fi
  name="$(basename "${source}" .mmd)"

  for variant in dark light; do
    staged="${WORK}/${name}-${variant}.mmd"
    theme_header "${variant}" > "${staged}"
    accent="$(cat "${WORK}/accent")"
    write_css "${variant}" "$(cat "${WORK}/text")"
    sed "s/%%ACCENT%%/${accent}/g" "${source}" >> "${staged}"

    npx -y -p @mermaid-js/mermaid-cli mmdc \
      -i "${staged}" \
      -o "${DIR}/${name}-${variant}.png" \
      -p "${WORK}/puppeteer.json" \
      -C "${WORK}/style-${variant}.css" \
      -b transparent \
      -s "${SCALE}"
  done

  echo "rendered ${name} (dark + light)"
done
