import QtQuick
import QtQuick.Controls

Flickable {
    id: page
    property var items: []
    property real pageHeight: 0
    property real pageWidth: 0
    contentWidth: Math.max(width, pageWidth)
    contentHeight: Math.max(height, pageHeight)
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar {}
    ScrollBar.horizontal: ScrollBar {}

    // Индексируем примитивы по вертикальным полосам при смене геометрии.
    // Длинные, fixed и sticky элементы храним отдельно, чтобы избежать
    // многократного добавления одного крупного фона в сотни полос.
    property int bandSize: 800
    property int band: Math.max(0, Math.floor(contentY / bandSize))
    property var bandIndex: ({})
    property var spanning: []
    property var pinned: []
    property var visibleItems: []
    function rebuildIndex() {
        let index = {}
        let longItems = []
        let fixedItems = []
        for (let i = 0; i < items.length; ++i) {
            let item = items[i]
            if (item.fixed || item.stick !== undefined) {
                fixedItems.push(i)
                continue
            }
            if (item.y + item.h < 0)
                continue
            let first = Math.max(0, Math.floor(item.y / bandSize))
            let last = Math.max(first, Math.floor((item.y + item.h) / bandSize))
            if (last - first > 32) {
                longItems.push(i)
                continue
            }
            for (let b = first; b <= last; ++b) {
                if (index[b] === undefined)
                    index[b] = []
                index[b].push(i)
            }
        }
        bandIndex = index
        spanning = longItems
        pinned = fixedItems
        refresh()
    }
    function refresh() {
        let start = Math.max(0, (band - 1) * bandSize)
        let end = (band + 2) * bandSize + height
        let first = Math.floor(start / bandSize)
        let last = Math.floor(end / bandSize)
        let candidates = new Set(pinned)
        for (let i of spanning)
            candidates.add(i)
        for (let b = first; b <= last; ++b) {
            let bucket = bandIndex[b]
            if (bucket !== undefined) {
                for (let i of bucket)
                    candidates.add(i)
            }
        }
        // Сохраняем порядок отрисовки при равном z-index.
        let ordered = Array.from(candidates).sort((a, b) => a - b)
        let result = []
        for (let i of ordered) {
            let item = items[i]
            if (item.fixed || item.stick !== undefined || (item.y < end && item.y + item.h >= start))
                result.push(item)
        }
        visibleItems = result
    }
    onItemsChanged: rebuildIndex()
    onBandChanged: refresh()
    onHeightChanged: refresh()

    Repeater {
        model: page.visibleItems
        delegate: nodeDelegate
    }

    Component {
        id: nodeDelegate
        Loader {
            id: entry
            required property var modelData
            property var spec: modelData
            x: spec.x + (spec.fixed ? page.contentX : 0)
            y: spec.y + (spec.fixed ? page.contentY :
                         spec.stick !== undefined ? Math.max(0, Math.min(spec.stop, page.contentY + spec.stick) - spec.anchor) : 0)
            z: spec.layer || 0
            opacity: spec.alpha === undefined ? 1 : spec.alpha
            width: spec.w
            height: spec.h
            sourceComponent: spec.kind === "clip" ? viewport :
                             spec.kind === "text" ? label :
                             spec.kind === "image" ? picture : box
            Component {
                id: viewport
                Flickable {
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    contentWidth: entry.spec.scrollX ? Math.max(width, entry.spec.fullWidth) : width
                    contentHeight: entry.spec.scrollY ? Math.max(height, entry.spec.fullHeight) : height
                    interactive: contentHeight > height || contentWidth > width
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                    ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AsNeeded }
                    Repeater {
                        model: entry.spec.children
                        delegate: nodeDelegate
                    }
                }
            }
            Component {
                id: label
                Text {
                    text: entry.spec.text
                    textFormat: Text.PlainText
                    color: entry.spec.color
                    font.family: entry.spec.family
                    font.pixelSize: entry.spec.size
                    font.bold: entry.spec.bold
                    font.italic: entry.spec.italic
                    font.underline: entry.spec.underline
                    font.strikeout: entry.spec.strike
                    renderType: Text.NativeRendering
                }
            }
            Component {
                id: picture
                Image {
                    source: entry.spec.url
                    fillMode: Image.Stretch
                    smooth: true
                }
            }
            Component {
                id: box
                Rectangle {
                    color: entry.spec.color
                    border.width: entry.spec.stroke
                    border.color: entry.spec.edge
                    radius: entry.spec.radius
                }
            }
        }
    }
}
