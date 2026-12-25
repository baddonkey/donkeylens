pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Dialogs
import QtQuick.Layouts

Rectangle {
    id: searchToolbar
    objectName: "searchToolbar"

    property bool aiEnabled: false
    property bool aiSearchMode: false
    property bool hybridSearchMode: false
    property string aiSearchPrecision: "normal"
    property color accentColor: Material.accentColor
    property string monoFontFamily: "monospace"
    property alias queryText: searchField.text
    property var imageSearchController: null
    readonly property bool imageSearchAvailable: aiEnabled && (aiSearchMode || hybridSearchMode) && imageSearchController !== null
    readonly property string imageLabel: imageSearchAvailable ? imageSearchController.imageSearchLabel : ""
    readonly property bool imageControlsFocused: cameraButton.activeFocus || removeImageButton.activeFocus
                                                 || partialMatchesButton.activeFocus || imagePrecisionSelector.activeFocus || imagePopup.opened
    // AI and Hybrid also show the precision control, so the query field needs its own row sooner.
    readonly property bool stacked: aiEnabled && width < (aiSearchMode || hybridSearchMode ? 520 : 395)
    readonly property bool compact: width < 520

    signal searchRequested(string query)
    signal aiSearchModeRequested(bool enabled)
    signal hybridSearchModeRequested()
    signal aiSearchPrecisionRequested(string precision)
    signal previewImageSearchRequested()

    function focusQuery(): void {
        searchField.forceActiveFocus()
    }

    onImageSearchAvailableChanged: if (!imageSearchAvailable) imagePopup.close()

    Layout.fillWidth: true
    readonly property int referenceRowHeight: imageLabel !== "" ? 36 : 0
    implicitHeight: (stacked ? 88 : 52) + referenceRowHeight
    color: Qt.rgba(accentColor.r, accentColor.g, accentColor.b, 0.07)

    GridLayout {
        anchors { fill: parent; leftMargin: 10; rightMargin: 10; topMargin: 8; bottomMargin: 8 + searchToolbar.referenceRowHeight }
        id: queryLayout
        columns: searchToolbar.stacked ? 2 : 4
        columnSpacing: 6
        rowSpacing: 6

        Rectangle {
            Layout.row: 0
            Layout.column: 0
            visible: searchToolbar.aiEnabled
            implicitWidth: searchToolbar.compact ? 116 : 138
            implicitHeight: 30
            radius: 4
            color: Qt.rgba(Material.foreground.r, Material.foreground.g, Material.foreground.b, 0.08)
            border.color: Qt.rgba(Material.foreground.r, Material.foreground.g, Material.foreground.b, 0.18)
            border.width: 1

            RowLayout {
                anchors.fill: parent
                spacing: 0

                Button {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    flat: true
                    text: qsTr("EXIF")
                    font.pixelSize: 11
                    font.bold: !searchToolbar.aiSearchMode && !searchToolbar.hybridSearchMode
                    highlighted: !searchToolbar.aiSearchMode && !searchToolbar.hybridSearchMode
                    onClicked: searchToolbar.aiSearchModeRequested(false)
                    topPadding: 0; bottomPadding: 0
                    leftPadding: 4; rightPadding: 4
                }

                Rectangle {
                    Layout.preferredWidth: 1
                    Layout.fillHeight: true
                    color: Qt.rgba(Material.foreground.r, Material.foreground.g, Material.foreground.b, 0.18)
                }

                Button {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    flat: true
                    text: qsTr("AI")
                    font.pixelSize: 11
                    font.bold: searchToolbar.aiSearchMode
                    highlighted: searchToolbar.aiSearchMode
                    onClicked: searchToolbar.aiSearchModeRequested(true)
                    topPadding: 0; bottomPadding: 0
                    leftPadding: 4; rightPadding: 4
                }

                Rectangle {
                    Layout.preferredWidth: 1
                    Layout.fillHeight: true
                    color: Qt.rgba(Material.foreground.r, Material.foreground.g, Material.foreground.b, 0.18)
                }

                Button {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    flat: true
                    text: qsTr("Hybrid")
                    objectName: "hybridSearchModeButton"
                    font.pixelSize: 11
                    font.bold: searchToolbar.hybridSearchMode
                    highlighted: searchToolbar.hybridSearchMode
                    onClicked: searchToolbar.hybridSearchModeRequested()
                    topPadding: 0; bottomPadding: 0
                    leftPadding: 4; rightPadding: 4
                }
            }
        }

        PrecisionSelector {
            objectName: "textPrecisionSelector"
            Layout.row: 0
            Layout.column: 1
            visible: searchToolbar.aiSearchMode || searchToolbar.hybridSearchMode
            compact: searchToolbar.compact
            precision: searchToolbar.aiSearchPrecision
            toolTips: ({
                fine: qsTr("Precise — score ≥ 0.22 (strictest)"),
                normal: qsTr("Balanced — score ≥ 0.20"),
                broad: qsTr("Broad — score ≥ 0.12 (most results)"),
            })
            onPrecisionRequested: (key) => searchToolbar.aiSearchPrecisionRequested(key)
        }

        Rectangle {
            Layout.row: searchToolbar.stacked ? 1 : 0
            Layout.column: searchToolbar.stacked ? 0 : 2
            Layout.fillWidth: true
            Layout.minimumWidth: 70
            implicitHeight: 36
            radius: 4
            color: Qt.rgba(Material.foreground.r, Material.foreground.g, Material.foreground.b, 0.07)
            border.color: searchField.activeFocus || fieldDrop.containsDrag ? searchToolbar.accentColor : Qt.rgba(Material.foreground.r, Material.foreground.g, Material.foreground.b, 0.2)
            border.width: 1

            DropArea {
                id: fieldDrop
                anchors.fill: parent
                enabled: searchToolbar.imageSearchAvailable
                onEntered: (drag) => { drag.accepted = drag.hasUrls }
                onDropped: (drop) => {
                    if (searchToolbar.imageSearchController.searchByImageUrls(drop.urls, searchField.text))
                        drop.acceptProposedAction()
                }
            }

            Label {
                anchors { left: parent.left; right: cameraButton.visible ? cameraButton.left : searchHelpButton.left; leftMargin: 10; verticalCenter: parent.verticalCenter }
                visible: searchField.text.length === 0
                elide: Text.ElideRight
                text: searchToolbar.hybridSearchMode ? qsTr("Search metadata and images…") :
                      searchToolbar.aiSearchMode ? qsTr("Describe what you’re looking for…") : qsTr("Search EXIF metadata…")
                font.pixelSize: 13
                opacity: 0.4
            }

            TextInput {
                id: searchField
                objectName: "searchField"
                anchors { left: parent.left; right: cameraButton.visible ? cameraButton.left : clearSearchButton.visible ? clearSearchButton.left : searchHelpButton.left; leftMargin: 10; rightMargin: 2; verticalCenter: parent.verticalCenter }
                font.pixelSize: 13
                color: Material.foreground
                selectedTextColor: "white"
                selectionColor: searchToolbar.accentColor
                clip: true
                Keys.onReturnPressed: searchToolbar.searchRequested(text)
                Keys.onEnterPressed: searchToolbar.searchRequested(text)
                Keys.onPressed: (event) => {
                    if (searchToolbar.imageSearchAvailable && event.matches(StandardKey.Paste))
                        event.accepted = searchToolbar.imageSearchController.pasteSearchImage(searchField.text)
                }
                TapHandler {
                    acceptedButtons: Qt.RightButton
                    onTapped: searchFieldMenu.openFor(searchField)
                }
            }

            Menu {
                id: searchFieldMenu
                objectName: "searchFieldMenu"
                property bool imagePasteAvailable: false

                function openFor(item) {
                    imagePasteAvailable = searchToolbar.imageSearchAvailable
                        && searchToolbar.imageSearchController.canPasteSearchImage()
                    item.forceActiveFocus()
                    popup()
                }

                MenuItem {
                    text: qsTr("Cut")
                    enabled: searchField.selectedText.length > 0
                    onTriggered: searchField.cut()
                }
                MenuItem {
                    text: qsTr("Copy")
                    enabled: searchField.selectedText.length > 0
                    onTriggered: searchField.copy()
                }
                MenuItem {
                    objectName: "searchFieldPasteItem"
                    text: searchFieldMenu.imagePasteAvailable ? qsTr("Paste image") : qsTr("Paste")
                    enabled: searchFieldMenu.imagePasteAvailable || searchField.canPaste
                    onTriggered: {
                        if (!searchFieldMenu.imagePasteAvailable
                                || !searchToolbar.imageSearchController.pasteSearchImage(searchField.text))
                            searchField.paste()
                    }
                }
                MenuItem {
                    text: qsTr("Select All")
                    enabled: searchField.text.length > 0
                    onTriggered: searchField.selectAll()
                }
            }

            ToolButton {
                id: cameraButton
                objectName: "searchByImageButton"
                anchors { right: clearSearchButton.visible ? clearSearchButton.left : searchHelpButton.visible ? searchHelpButton.left : parent.right; rightMargin: 2; verticalCenter: parent.verticalCenter }
                visible: searchToolbar.imageSearchAvailable
                width: 28; height: 30
                padding: 3
                icon.source: "../../assets/camera_icon.svg"
                icon.width: 18; icon.height: 18
                Accessible.name: qsTr("Search by image")
                ToolTip.text: Accessible.name
                ToolTip.visible: hovered
                ToolTip.delay: 400
                onClicked: imagePopup.open()
                Keys.onReturnPressed: imagePopup.open()
                Keys.onEnterPressed: imagePopup.open()
            }

            Item {
                id: clearSearchButton
                objectName: "clearSearchButton"
                anchors { right: searchToolbar.aiSearchMode ? parent.right : searchHelpButton.left; rightMargin: 2; verticalCenter: parent.verticalCenter }
                width: 20; height: 20
                visible: searchField.text.length > 0

                Text {
                    anchors.centerIn: parent
                    text: "×"
                    font.pixelSize: 16
                    color: Material.foreground
                    opacity: clearSearchMouse.containsMouse ? 1.0 : 0.45
                    Behavior on opacity { NumberAnimation { duration: 80 } }
                }

                MouseArea {
                    id: clearSearchMouse
                    objectName: "clearSearchMouse"
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        searchField.text = ""
                        searchField.forceActiveFocus()
                        searchToolbar.searchRequested("")
                    }
                }
            }

            Item {
                id: searchHelpButton
                anchors { right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter }
                width: 20; height: 20
                visible: !searchToolbar.aiSearchMode

                Text {
                    anchors.centerIn: parent
                    text: "?"
                    font.pixelSize: 13
                    font.bold: true
                    color: Material.foreground
                    opacity: searchHelpHover.hovered ? 1.0 : 0.45
                    Behavior on opacity { NumberAnimation { duration: 80 } }
                }

                HoverHandler { id: searchHelpHover }

                ToolTip {
                    id: searchHelpTip
                    visible: searchHelpHover.hovered
                    delay: 300
                    timeout: 20000
                    x: -contentItem.implicitWidth + searchHelpButton.width
                    y: searchHelpButton.height + 6
                    padding: 12

                    contentItem: ColumnLayout {
                        spacing: 8

                        Label {
                            text: qsTr("Search syntax")
                            font.pixelSize: 13
                            font.bold: true
                            color: searchToolbar.accentColor
                        }

                        GridLayout {
                            columns: 2
                            columnSpacing: 16
                            rowSpacing: 4

                            Label { text: qsTr("Example"); font.pixelSize: 11; font.bold: true; opacity: 0.65 }
                            Label { text: qsTr("Meaning"); font.pixelSize: 11; font.bold: true; opacity: 0.65 }

                            Label { text: "Canon EOS R5"; font.family: searchToolbar.monoFontFamily; font.pixelSize: 12 }
                            Label { text: qsTr("all terms in indexed text"); font.pixelSize: 12 }

                            Label { text: "Switzerland 2024"; font.family: searchToolbar.monoFontFamily; font.pixelSize: 12 }
                            Label { text: qsTr("both tokens (implicit AND)"); font.pixelSize: 12 }

                            Label { text: "canon OR nikon"; font.family: searchToolbar.monoFontFamily; font.pixelSize: 12 }
                            Label { text: qsTr("either token"); font.pixelSize: 12 }

                            Label { text: "\"red deer\" NOT captive"; font.family: searchToolbar.monoFontFamily; font.pixelSize: 12 }
                            Label { text: qsTr("phrase, excluding the second term"); font.pixelSize: 12 }

                            Label { text: "\"golden eagle\""; font.family: searchToolbar.monoFontFamily; font.pixelSize: 12 }
                            Label { text: qsTr("exact phrase"); font.pixelSize: 12 }

                            Label { text: "Fuji*"; font.family: searchToolbar.monoFontFamily; font.pixelSize: 12 }
                            Label { text: qsTr("prefix wildcard"); font.pixelSize: 12 }

                            Label { text: "tags:=\"red deer, landscape\""; font.family: searchToolbar.monoFontFamily; font.pixelSize: 12 }
                            Label { text: qsTr("all exact tag values; exclusions apply"); font.pixelSize: 12 }

                            Label { text: "description:=\"sunset\""; font.family: searchToolbar.monoFontFamily; font.pixelSize: 12 }
                            Label { text: qsTr("substring in embedded or custom description"); font.pixelSize: 12 }

                            Label { text: "embedded-tags:=\"landscape\""; font.family: searchToolbar.monoFontFamily; font.pixelSize: 12 }
                            Label { text: qsTr("non-excluded embedded keywords"); font.pixelSize: 12 }

                            Label { text: "custom-tags:=\"summer holiday\""; font.family: searchToolbar.monoFontFamily; font.pixelSize: 12 }
                            Label { text: qsTr("custom sidecar tags only"); font.pixelSize: 12 }

                            Label { text: "text:=\"golden eagle\""; font.family: searchToolbar.monoFontFamily; font.pixelSize: 12 }
                            Label { text: qsTr("phrase in non-tag text"); font.pixelSize: 12 }

                            Label { text: "text-not:=\"captive\""; font.family: searchToolbar.monoFontFamily; font.pixelSize: 12 }
                            Label { text: qsTr("exclude phrase from non-tag text"); font.pixelSize: 12 }

                            Label { text: "(Canon OR Nikon) tags:=\"wildlife\""; font.family: searchToolbar.monoFontFamily; font.pixelSize: 12 }
                            Label { text: qsTr("FTS OR plus an exact tag"); font.pixelSize: 12 }

                            Label { text: "tags:=\"red deer\" AND description:=\"golden\""; font.family: searchToolbar.monoFontFamily; font.pixelSize: 12 }
                            Label { text: qsTr("exact tag AND description"); font.pixelSize: 12 }

                            Label { text: "tags:=\"cat, playing\" OR text:=\"green\""; font.family: searchToolbar.monoFontFamily; font.pixelSize: 12 }
                            Label { text: qsTr("exact tags OR non-tag text"); font.pixelSize: 12 }

                            Label { visible: searchToolbar.hybridSearchMode; text: "Canon ai:=\"deer\""; font.family: searchToolbar.monoFontFamily; font.pixelSize: 12 }
                            Label { visible: searchToolbar.hybridSearchMode; text: qsTr("metadata AND visual match"); font.pixelSize: 12 }
                        }

                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 1
                            color: Qt.rgba(Material.foreground.r, Material.foreground.g, Material.foreground.b, 0.15)
                        }

                        Label {
                            text: qsTr("Tips")
                            font.pixelSize: 13
                            font.bold: true
                            color: searchToolbar.accentColor
                        }

                        Label {
                            text: qsTr("• Operators AND, OR, NOT must be UPPERCASE\n• Quote multi-word phrases\n• In ExifTool keys (e.g. GPS:GPSLatitude) the colon acts as a separator")
                            font.pixelSize: 12
                            lineHeight: 1.25
                            wrapMode: Text.WordWrap
                        }
                    }
                }
            }
        }

        Button {
            id: searchButton
            Layout.row: searchToolbar.stacked ? 1 : 0
            Layout.column: searchToolbar.stacked ? 1 : 3
            text: qsTr("Search")
            highlighted: true
            implicitHeight: 36
            Layout.preferredWidth: searchToolbar.compact ? 64 : implicitWidth
            font.pixelSize: 13
            onClicked: searchToolbar.searchRequested(searchField.text)
        }
    }

    RowLayout {
        id: imageReferenceRow
        objectName: "imageReferenceRow"
        anchors {
            left: parent.left; right: parent.right; bottom: parent.bottom
            leftMargin: 10; bottomMargin: 8
            // Long names end at the query field's right edge, unless the row needs the full width.
            rightMargin: 10 + (searchToolbar.width < 395 ? 0 : searchButton.width + queryLayout.columnSpacing)
        }
        height: 30
        visible: searchToolbar.imageLabel !== ""
        spacing: 5

        Image {
            Layout.preferredWidth: 30
            Layout.preferredHeight: 28
            source: parent.visible ? searchToolbar.imageSearchController.imageSearchThumbnail : ""
            fillMode: Image.PreserveAspectFit
            cache: false
        }
        Label {
            objectName: "imageReferenceLabel"
            // Only as wide as the name, so the controls follow it directly.
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.maximumWidth: Math.ceil(implicitWidth)
            text: searchToolbar.imageLabel
            elide: Text.ElideRight
            font.pixelSize: 13
        }
        PrecisionSelector {
            id: imagePrecisionSelector
            objectName: "imagePrecisionSelector"
            compact: searchToolbar.compact
            precision: imageReferenceRow.visible ? searchToolbar.imageSearchController.imageSearchPrecision : "normal"
            toolTips: ({
                fine: qsTr("Closest matches"),
                normal: qsTr("Balanced visual matches"),
                broad: qsTr("More visual variation"),
            })
            onPrecisionRequested: (key) => searchToolbar.imageSearchController.setImageSearchPrecision(key)
        }
        ToolButton {
            id: partialMatchesButton
            objectName: "partialMatchesButton"
            Layout.preferredHeight: 26
            checkable: true
            checked: parent.visible && searchToolbar.imageSearchController.imageSearchPartialMatches
            text: qsTr("Partial")
            font.pixelSize: 11
            font.bold: checked
            highlighted: checked
            topPadding: 0; bottomPadding: 0
            leftPadding: 6; rightPadding: 6
            Accessible.name: qsTr("Include partial matches")
            ToolTip.text: qsTr("Also find photos that match part of this image, e.g. a close-up of someone in a group shot")
            ToolTip.visible: hovered
            ToolTip.delay: 600
            onToggled: searchToolbar.imageSearchController.setImageSearchPartialMatches(checked)
        }
        ToolButton {
            id: removeImageButton
            objectName: "removeImageSearchButton"
            Layout.preferredWidth: 24
            Layout.preferredHeight: 30
            padding: 0
            text: "×"
            Accessible.name: qsTr("Remove image reference")
            ToolTip.text: Accessible.name
            ToolTip.visible: hovered
            onClicked: {
                searchToolbar.imageSearchController.removeImageSearch(searchField.text)
                searchToolbar.focusQuery()
            }
            Keys.onReturnPressed: clicked()
            Keys.onEnterPressed: clicked()
        }
        Item { Layout.fillWidth: true; Layout.leftMargin: -imageReferenceRow.spacing }
    }

    FileDialog {
        id: imageFileDialog
        title: qsTr("Choose an image")
        fileMode: FileDialog.OpenFile
        nameFilters: searchToolbar.imageSearchAvailable
                     ? [searchToolbar.imageSearchController.imageSearchFileFilter()] : []
        onAccepted: {
            if (searchToolbar.imageSearchAvailable)
                searchToolbar.imageSearchController.searchByImageUrls([selectedFile], searchField.text)
            cameraButton.forceActiveFocus()
        }
        onRejected: cameraButton.forceActiveFocus()
    }

    Popup {
        id: imagePopup
        objectName: "searchByImagePopup"
        parent: Overlay.overlay
        readonly property point anchorPoint: cameraButton.parent.mapToItem(parent, cameraButton.x + cameraButton.width, cameraButton.y + cameraButton.height)
        width: Math.min(290, parent ? parent.width - 12 : 290)
        x: Math.max(6, anchorPoint.x - width)
        y: anchorPoint.y + 4
        modal: false
        focus: true
        closePolicy: Popup.CloseOnPressOutside
        onOpened: contentItem.forceActiveFocus()
        background: Rectangle {
            color: Material.dialogColor
            border.color: searchToolbar.accentColor
            radius: 6

            DropArea {
                id: popupDrop
                anchors.fill: parent
                onEntered: (drag) => { drag.accepted = drag.hasUrls }
                onDropped: (drop) => {
                    if (searchToolbar.imageSearchController.searchByImageUrls(drop.urls, searchField.text)) {
                        drop.acceptProposedAction()
                        imagePopup.close()
                        cameraButton.forceActiveFocus()
                    }
                }
            }
        }

        contentItem: ColumnLayout {
            spacing: 8
            Keys.onEscapePressed: {
                imagePopup.close()
                cameraButton.forceActiveFocus()
            }
            Keys.onPressed: (event) => {
                if (searchToolbar.imageSearchAvailable && event.matches(StandardKey.Paste)) {
                    event.accepted = searchToolbar.imageSearchController.pasteSearchImage(searchField.text)
                    if (event.accepted)
                        imagePopup.close()
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Label { Layout.fillWidth: true; text: qsTr("Search by image"); font.bold: true }
                ToolButton {
                    text: "×"
                    Accessible.name: qsTr("Close")
                    onClicked: {
                        imagePopup.close()
                        cameraButton.forceActiveFocus()
                    }
                }
            }
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 72
                radius: 4
                color: popupDrop.containsDrag ? searchToolbar.color : "transparent"
                border.color: popupDrop.containsDrag ? searchToolbar.accentColor : Material.dividerColor
                Label {
                    anchors.fill: parent
                    text: qsTr("Drop or paste one image here")
                    wrapMode: Text.WordWrap
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
            }
            RowLayout {
                Button {
                    Layout.fillWidth: true
                    text: qsTr("Choose file…")
                    highlighted: true
                    onClicked: {
                        imagePopup.close()
                        imageFileDialog.open()
                    }
                }
                Button {
                    Layout.fillWidth: true
                    text: qsTr("Use preview")
                    enabled: searchToolbar.imageSearchAvailable && searchToolbar.imageSearchController.canSearchByPreview
                    onClicked: {
                        searchToolbar.previewImageSearchRequested()
                        imagePopup.close()
                        cameraButton.forceActiveFocus()
                    }
                }
            }
            Label {
                Layout.fillWidth: true
                text: qsTr("Search indexed photos on this device")
                font.pixelSize: 11
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
            }
        }
    }
}
