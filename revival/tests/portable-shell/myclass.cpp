#include "myclass.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonArray>
#include <QJsonValue>
#include <QSettings>
#include <QStandardPaths>
#include <QDateTime>
#include <QDebug>
#include <QTextStream>

MyClass::MyClass(QObject *parent) : QObject(parent)
{
    qInfo() << "PORTABLE MyClass: constructed; state dir" << stateDir();
}

QString MyClass::stateDir() const
{
    QString d = qEnvironmentVariable("SP_UDISK", QStringLiteral("/mnt/UDISK"));
    QDir().mkpath(d);
    return d;
}

QString MyClass::storagePath() const { return stateDir() + "/QtStorage.json"; }
QString MyClass::configPath()  const { return stateDir() + "/QtConfig.config"; }
QString MyClass::logPath()     const { return stateDir() + "/printer_logs/qt.log"; }

QString MyClass::getConfig(const QString &key)
{
    QSettings s(configPath(), QSettings::IniFormat);
    QString v = s.value(key, QStringLiteral("top")).toString();
    qInfo() << "PORTABLE getConfig" << key << "=" << v;
    return v;
}

void MyClass::setConfig(const QString &key, const QString &value)
{
    QSettings s(configPath(), QSettings::IniFormat);
    s.setValue(key, value);
    if (key == QLatin1String("screen_direction"))
        s.setValue(QStringLiteral("logo_rotate"), value == QLatin1String("bottom") ? QStringLiteral("1") : QStringLiteral("0"));
    s.sync();
    qInfo() << "PORTABLE setConfig" << key << "=" << value;
}

bool MyClass::getAdaptation()
{
    return m_adaptation;
}

void MyClass::setAdaptation(bool value)
{
    m_adaptation = value;
    qInfo() << "PORTABLE setAdaptation" << value;
}

void MyClass::reboot()
{
    // Vendor writes /tmp/browser_reload; monitor_service watches it and reloads
    // the browser. We only record the request (no service interaction).
    QFile f(QStringLiteral("/tmp/browser_reload"));
    if (f.open(QIODevice::Append | QIODevice::Text)) {
        QTextStream ts(&f);
        ts << "system time::" << QDateTime::currentDateTime().toString("yyyy-MM-dd hh:mm:ss")
           << "] Sensitive operation monitoring::reboot\n";
    }
    qInfo() << "PORTABLE reboot (simulated browser reload request)";
    emit msgEvent(QStringLiteral("reboot requested (simulated)"));
}

void MyClass::flipScreen()
{
    qInfo() << "PORTABLE flipScreen (simulated; vendor calls /sbin/fw_setenv logo_rotate)";
}

void MyClass::recordLogs(const QString &text)
{
    QDir().mkpath(QFileInfo(logPath()).absolutePath());
    QFile f(logPath());
    if (f.open(QIODevice::Append | QIODevice::Text)) {
        QTextStream ts(&f);
        ts << QDateTime::currentDateTime().toString("yyyy-MM-dd hh:mm:ss") << " " << text << "\n";
    }
    qInfo() << "PORTABLE recordLogs:" << text;
}

void MyClass::loadfinished()
{
    QFile f(QStringLiteral("/tmp/web_load_done"));
    f.open(QIODevice::WriteOnly);
    f.write("1");
    qInfo() << "PORTABLE loadfinished (marker written)";
}

void MyClass::unzip(const QString &filename, const QString &oringin)
{
    qInfo() << "PORTABLE unzip requested (simulated):" << filename << oringin;
    respond(QStringLiteral("unzip"), 201, QJsonValue(), QStringLiteral("simulated: unzip not available"));
}

void MyClass::onUrlChange(const QString &url)
{
    m_lastUrl = url;
    qInfo() << "PORTABLE onUrlChange" << url;
}

void MyClass::setbrightness(bool state)
{
    qInfo() << "PORTABLE setbrightness" << state << "(simulated; vendor runs 'brightness -s')";
}

void MyClass::setLocalMachineInfo(const QJsonObject &info)
{
    m_localMachineInfo = info;
    qInfo() << "PORTABLE setLocalMachineInfo:" << QJsonDocument(info).toJson(QJsonDocument::Compact);
}

void MyClass::saveStorage(const QJsonObject &obj)
{
    QFile f(storagePath());
    if (f.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
        f.write(QJsonDocument(obj).toJson(QJsonDocument::Compact));
        f.close();
    }
}

void MyClass::respond(const QString &method, int code, const QJsonValue &data, const QString &msg)
{
    QJsonObject o;
    o.insert(QStringLiteral("method"), method);
    o.insert(QStringLiteral("code"), code);
    if (!data.isUndefined())
        o.insert(QStringLiteral("data"), data);
    if (!msg.isEmpty())
        o.insert(QStringLiteral("msg"), msg);
    qInfo() << "PORTABLE <-" << QJsonDocument(o).toJson(QJsonDocument::Compact);
    emit webMsgEvent(o);
}

void MyClass::onJsonMsg(const QJsonObject &json)
{
    const QString method = json.value(QStringLiteral("method")).toString();
    const QJsonValue params = json.value(QStringLiteral("params"));
    qInfo() << "PORTABLE <- request" << QJsonDocument(json).toJson(QJsonDocument::Compact);

    // Methods the vendor QML handles itself (window main.qml onQmlMsgEvent).
    static const QStringList qmlHandled = {
        "changeDirection", "getKeybordSize", "openSubWindow", "closeSubWindow",
        "toPageAfterCloseSubWindow", "reboot", "printToPdf"
    };
    if (qmlHandled.contains(method)) {
        emit qmlMsgEvent(json);
        return;
    }

    // Simulated native side for the frontend Json bridge methods.
    if (method == QLatin1String("getStorage")) {
        QFile f(storagePath());
        QJsonObject obj;
        if (f.open(QIODevice::ReadOnly)) {
            QJsonDocument d = QJsonDocument::fromJson(f.readAll());
            if (d.isObject()) obj = d.object();
        }
        respond(method, 100, obj);
    } else if (method == QLatin1String("setStorage")) {
        QJsonObject cur;
        QFile f(storagePath());
        if (f.open(QIODevice::ReadOnly)) {
            QJsonDocument d = QJsonDocument::fromJson(f.readAll());
            if (d.isObject()) cur = d.object();
        }
        if (params.isObject()) {
            const QJsonObject p = params.toObject();
            for (auto it = p.begin(); it != p.end(); ++it) cur.insert(it.key(), it.value());
        }
        saveStorage(cur);
        respond(method, 100, QJsonValue::Null);
    } else if (method == QLatin1String("clearStorage")) {
        QFile::remove(storagePath());
        respond(method, 100, QJsonValue::Null);
    } else if (method == QLatin1String("getNetwork")) {
        QJsonArray arr;
        QJsonObject eth; eth.insert("type", "ethernet"); eth.insert("name", "eth0");
        eth.insert("address", "192.168.178.70"); eth.insert("isIPv4", true); eth.insert("isLocalHost", false);
        arr.append(eth);
        QJsonObject wl; wl.insert("type", "wireless"); wl.insert("name", "wlan0");
        wl.insert("address", "192.168.178.70"); wl.insert("isIPv4", true); wl.insert("isLocalHost", false);
        arr.append(wl);
        respond(method, 100, arr);
    } else if (method == QLatin1String("getMemoryInfo")) {
        QJsonObject o; o.insert("MemTotal", 990000); o.insert("MemFree", 500000); o.insert("MemAvailable", 700000);
        respond(method, 100, o);
    } else if (method == QLatin1String("loadfinish") || method == QLatin1String("brightnessCheck")
               || method == QLatin1String("launchKlipper") || method == QLatin1String("watchdogSetting")
               || method == QLatin1String("pressureCPU") || method == QLatin1String("dispressureCPU")
               || method == QLatin1String("setSoftKeyboardAdaptation") || method == QLatin1String("saveTestReport")
               || method == QLatin1String("loadWebside") || method == QLatin1String("setAutofocus")
               || method == QLatin1String("setManualfocus")) {
        respond(method, 100, QJsonValue::Null);
    } else if (method == QLatin1String("getFileList")) {
        QJsonObject o;
        o.insert("totalnum", 0);
        o.insert("filelist", QJsonArray());
        o.insert("pagination", QJsonObject());
        respond(method, 100, o);
    } else if (method == QLatin1String("getGcodeImage") || method == QLatin1String("stripstl")
               || method == QLatin1String("stripgcode") || method == QLatin1String("stripcxbin")
               || method == QLatin1String("getGcodeInfo")) {
        respond(method, 100, QJsonArray());
    } else if (method == QLatin1String("getSensor")) {
        respond(method, 100, QStringLiteral("success"));
    } else if (method == QLatin1String("checkTestReport")) {
        QJsonObject o; o.insert("result", false);
        respond(method, 100, o);
    } else if (method == QLatin1String("isSupportManualfocus")) {
        QJsonObject o; o.insert("isSupport", false); o.insert("isAutoFocus", false);
        o.insert("focusValue", 0); o.insert("controls", QJsonArray());
        respond(method, 100, o);
    } else if (method == QLatin1String("qtRequestGet")) {
        QJsonObject o; o.insert("rotate", "0");
        respond(method, 100, o);
    } else if (method == QLatin1String("compileConfig")) {
        respond(method, 100, QJsonObject());
    } else if (method == QLatin1String("saveCanvas")) {
        respond(method, 100, QJsonValue::Null);
    } else if (method == QLatin1String("uploadfile")) {
        respond(method, 201, QJsonValue(), QStringLiteral("simulated: upload not available"));
    } else if (method == QLatin1String("test")) {
        respond(method, 100, QJsonValue::Null);
    } else {
        qWarning() << "PORTABLE unhandled bridge method" << method;
        respond(method, 404, QJsonValue(), QStringLiteral("simulated: method not implemented"));
    }
}
