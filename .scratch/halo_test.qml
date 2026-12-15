import QtQuick
import QtQuick.Effects
Rectangle { width: 260; height: 90; color: "#d8d8d8"
  Rectangle { x:0; y:40; width:260; height:6; color:"#2a9d4a" }
  Row { anchors.centerIn: parent; spacing: 30
    Text { text: "62.5"; font.pixelSize: 20; color: Qt.rgb(240/255,178/255,110/255)
      layer.enabled: true
      layer.effect: MultiEffect { shadowEnabled: true; shadowHorizontalOffset: 0; shadowVerticalOffset: 0; shadowBlur: 0.5; shadowScale: 1.08; shadowColor: Qt.rgba(0,0,0,0.9) } }
    Text { text: "62.5"; font.pixelSize: 20; color: Qt.rgb(240/255,178/255,110/255) }
  }
}