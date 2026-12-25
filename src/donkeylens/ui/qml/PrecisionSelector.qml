pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts

// Fine / Normal / Broad choice, used for the text query and for the reference photo.
FocusScope {
    id: selector

    property string precision: "normal"
    property bool compact: false
    // Tooltip text for each precision key.
    property var toolTips: ({})

    signal precisionRequested(string key)

    implicitWidth: compact ? 124 : 148
    implicitHeight: 30

    Rectangle {
        anchors.fill: parent
        radius: 4
        color: Qt.rgba(Material.foreground.r, Material.foreground.g, Material.foreground.b, 0.08)
        border.color: Qt.rgba(Material.foreground.r, Material.foreground.g, Material.foreground.b, 0.18)
        border.width: 1

        RowLayout {
            anchors.fill: parent
            spacing: 0

            Repeater {
                model: [
                    { key: "fine", label: qsTr("Fine") },
                    { key: "normal", label: qsTr("Normal") },
                    { key: "broad", label: qsTr("Broad") },
                ]

                delegate: RowLayout {
                    id: choice
                    required property int index
                    required property var modelData
                    spacing: 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    Rectangle {
                        visible: choice.index > 0
                        Layout.preferredWidth: 1
                        Layout.fillHeight: true
                        color: Qt.rgba(Material.foreground.r, Material.foreground.g, Material.foreground.b, 0.18)
                    }

                    Button {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        flat: true
                        text: choice.modelData.label
                        font.pixelSize: 11
                        font.bold: selector.precision === choice.modelData.key
                        highlighted: selector.precision === choice.modelData.key
                        onClicked: selector.precisionRequested(choice.modelData.key)
                        topPadding: 0; bottomPadding: 0
                        leftPadding: 4; rightPadding: 4
                        ToolTip.text: selector.toolTips[choice.modelData.key] ?? ""
                        ToolTip.visible: hovered
                        ToolTip.delay: 600
                    }
                }
            }
        }
    }
}
