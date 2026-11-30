
import QtQuick
import Nxt.Controls
import Nxt.Tree
import Nxt.Inspector
Rectangle {
    id: host
    width: 120; height: 200
    property var ran: []
    Component { id: menuComponent; ContextMenu {} }
    function open(data) {
        var menu = menuComponent.createObject(host);
        menu.load(data);
        menu.chosen.connect(function (command) {
            host.ran = host.ran.concat([command]);
        });
        menu.popup(20, 20);
        return menu;
    }
}
