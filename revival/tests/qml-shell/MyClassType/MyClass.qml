// Stand-in for the vendor's C++ "MyClass" QML type.
//
// Evidence: /usr/bin/qt-browser exports
//   MyClass::qmlMsgEvent(QJsonObject const&)
//   MyClass::webMsgEvent(QJsonObject const&)
//   MyClass::msgEvent(QString const&)
//   QQmlPrivate::createInto<MyClass>
// and the vendor QML calls myobj.{getConfig,setConfig,getAdaptation,setAdaptation,
// recordLogs,reboot,flipScreen,onUrlChange,webMsgEvent}.
//
// This stub mirrors that surface so the vendor main.qml loads unmodified
// (except the proprietary `import MyClassType 1.0` line).
import QtQuick 2.2

QtObject {
    id: root

    signal qmlMsgEvent(var json)

    property string screenDirection: "top"
    property string adaptation: "stable"

    function getConfig(key) {
        if (key === "screen_direction") return root.screenDirection
        return ""
    }
    function setConfig(key, value) {
        if (key === "screen_direction") root.screenDirection = value
    }
    function getAdaptation() { return root.adaptation }
    function setAdaptation(value) { root.adaptation = value }
    function onUrlChange(url) { console.log("STUB onUrlChange:", url) }
    function recordLogs(text) { console.log("STUB recordLogs:", text) }
    function webMsgEvent(obj) { console.log("STUB webMsgEvent:", JSON.stringify(obj)) }
    function reboot() { console.log("STUB reboot") }
    function flipScreen() { console.log("STUB flipScreen") }
}
