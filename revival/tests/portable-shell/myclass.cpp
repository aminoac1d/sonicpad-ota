#include "myclass.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonArray>
#include <QJsonValue>
#include <QHash>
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

QString MyClass::compileKlipperConfig(const QJsonObject &request) const
{
    const QString controller = request.value(QStringLiteral("controller")).toString();
    const QString model = request.value(QStringLiteral("MCU")).toString();
    const QString boot = request.value(QStringLiteral("Bootloader")).toString();
    const QString clock = request.value(QStringLiteral("Clock")).toString();
    const QString iface = request.value(QStringLiteral("Interface")).toString();
    const bool extra = request.value(QStringLiteral("extraOptions")).toBool();
    if (controller != QLatin1String("STM32") || model.isEmpty())
        return QString();

    static const QHash<QString, QString> models = {
        {QStringLiteral("STM32F103"), QStringLiteral("stm32f103xe")},
        {QStringLiteral("STM32F207"), QStringLiteral("stm32f207xx")},
        {QStringLiteral("STM32F401"), QStringLiteral("stm32f401xc")},
        {QStringLiteral("STM32F405"), QStringLiteral("stm32f405xx")},
        {QStringLiteral("STM32F407"), QStringLiteral("stm32f407xx")},
        {QStringLiteral("STM32F429"), QStringLiteral("stm32f429xx")},
        {QStringLiteral("STM32F446"), QStringLiteral("stm32f446xx")},
        {QStringLiteral("STM32F031"), QStringLiteral("stm32f031x6")},
        {QStringLiteral("STM32F042"), QStringLiteral("stm32f042x6")},
        {QStringLiteral("STM32F070"), QStringLiteral("stm32f070xb")},
        {QStringLiteral("STM32F072"), QStringLiteral("stm32f072xb")},
        {QStringLiteral("STM32H743"), QStringLiteral("stm32h743xx")},
        {QStringLiteral("STM32H750"), QStringLiteral("stm32h750xx")}
    };
    if (!models.contains(model))
        return QString();

    static const QHash<QString, QString> boots = {
        // The original frontend sends the numeric offset value; accept the
        // human-readable labels too for bridge-contract diagnostics.
        {QStringLiteral("4000"), QStringLiteral("4000")},
        {QStringLiteral("10000"), QStringLiteral("10000")},
        {QStringLiteral("0000"), QStringLiteral("0000")},
        {QStringLiteral("8000"), QStringLiteral("8000")},
        {QStringLiteral("7000"), QStringLiteral("7000")},
        {QStringLiteral("5000"), QStringLiteral("5000")},
        {QStringLiteral("8800"), QStringLiteral("8800")},
        {QStringLiteral("800"), QStringLiteral("800")},
        {QStringLiteral("1000"), QStringLiteral("1000")},
        {QStringLiteral("C000"), QStringLiteral("C000")},
        {QStringLiteral("20200"), QStringLiteral("20200")},
        {QStringLiteral("20000"), QStringLiteral("20000")},
        {QStringLiteral("8KiB bootloader (stm32duino)"), QStringLiteral("2000")},
        {QStringLiteral("8KiB bootloader"), QStringLiteral("2000")},
        {QStringLiteral("20KiB bootloader"), QStringLiteral("5000")},
        {QStringLiteral("28KiB bootloader"), QStringLiteral("7000")},
        {QStringLiteral("32KiB bootloader"), QStringLiteral("8000")},
        {QStringLiteral("34KiB bootloader (Chitu v6 Bootloader)"), QStringLiteral("8800")},
        {QStringLiteral("64KiB bootloader"), QStringLiteral("10000")},
        {QStringLiteral("2KiB bootloader (HID Bootloader)"), QStringLiteral("800")},
        {QStringLiteral("4KiB bootloader"), QStringLiteral("1000")},
        {QStringLiteral("16KiB bootloader (HID Bootloader)"), QStringLiteral("4000")},
        {QStringLiteral("48KiB bootloader (MKS Robin Nano V3)"), QStringLiteral("C000")},
        {QStringLiteral("128KiB bootloader with 512 byte offset (Prusa Buddy)"), QStringLiteral("20200")},
        {QStringLiteral("128KiB bootloader (SKR SE BX v2.0)"), QStringLiteral("20000")},
        {QStringLiteral("No bootloader"), QStringLiteral("0000")}
    };
    static const QHash<QString, QString> clocks = {
        {QStringLiteral("8000000"), QStringLiteral("8M")},
        {QStringLiteral("12000000"), QStringLiteral("12M")},
        {QStringLiteral("16000000"), QStringLiteral("16M")},
        {QStringLiteral("25000000"), QStringLiteral("25M")},
        {QStringLiteral("1"), QStringLiteral("INTERNAL")},
        {QStringLiteral("8 MHz crystal"), QStringLiteral("8M")},
        {QStringLiteral("12 MHz crystal"), QStringLiteral("12M")},
        {QStringLiteral("16 MHz crystal"), QStringLiteral("16M")},
        {QStringLiteral("25 MHz crystal"), QStringLiteral("25M")},
        {QStringLiteral("Internal clock"), QStringLiteral("INTERNAL")}
    };
    static const QHash<QString, QString> ifaces = {
        {QStringLiteral("USB_PA11_PA12"), QStringLiteral("STM32_USB_PA11_PA12")},
        {QStringLiteral("USB_PA11_PA12_REMAP"), QStringLiteral("STM32_USB_PA11_PA12_REMAP")},
        {QStringLiteral("SERIAL_USART1"), QStringLiteral("STM32_SERIAL_USART1")},
        {QStringLiteral("SERIAL_USART1_ALT_PB7_PB6"), QStringLiteral("STM32_SERIAL_USART1_ALT_PB7_PB6")},
        {QStringLiteral("SERIAL_USART2"), QStringLiteral("STM32_SERIAL_USART2")},
        {QStringLiteral("SERIAL_USART2_ALT_PA15_PA14"), QStringLiteral("STM32_SERIAL_USART2_ALT_PA15_PA14")},
        {QStringLiteral("SERIAL_USART2_ALT_PD6_PD5"), QStringLiteral("STM32_SERIAL_USART2_ALT_PD6_PD5")},
        {QStringLiteral("SERIAL_USART3"), QStringLiteral("STM32_SERIAL_USART3")},
        {QStringLiteral("SERIAL_USART3_ALT_PD9_PD8"), QStringLiteral("STM32_SERIAL_USART3_ALT_PD9_PD8")},
        {QStringLiteral("SERIAL_USART4"), QStringLiteral("STM32_SERIAL_UART4")},
        {QStringLiteral("CANBUS_PA11_PA12"), QStringLiteral("STM32_CANBUS_PA11_PA12")},
        {QStringLiteral("CANBUS_PB8_PB9"), QStringLiteral("STM32_MMENU_CANBUS_PB8_PB9")},
        {QStringLiteral("CANBUS_PI9_PH13"), QStringLiteral("STM32_MMENU_CANBUS_PI9_PH13")},
        {QStringLiteral("CANBUS_PB5_PB6"), QStringLiteral("STM32_MMENU_CANBUS_PB5_PB6")},
        {QStringLiteral("CANBUS_PB12_PB13"), QStringLiteral("STM32_MMENU_CANBUS_PB12_PB13")},
        {QStringLiteral("CANBUS_PD0_PD1"), QStringLiteral("STM32_MMENU_CANBUS_PD0_PD1")},
        {QStringLiteral("USB (on PA11/PA12)"), QStringLiteral("STM32_USB_PA11_PA12")},
        {QStringLiteral("USB (on PA9/PA10)"), QStringLiteral("STM32_USB_PA11_PA12_REMAP")},
        {QStringLiteral("Serial (on USART1 PA10/PA9)"), QStringLiteral("STM32_SERIAL_USART1")},
        {QStringLiteral("Serial (on USART1 PB7/PB6)"), QStringLiteral("STM32_SERIAL_USART1_ALT_PB7_PB6")},
        {QStringLiteral("Serial (on USART2 PA3/PA2)"), QStringLiteral("STM32_SERIAL_USART2")},
        {QStringLiteral("Serial (on USART2 PA15/PA14)"), QStringLiteral("STM32_SERIAL_USART2_ALT_PA15_PA14")},
        {QStringLiteral("Serial (on USART2 PD6/PD5)"), QStringLiteral("STM32_SERIAL_USART2_ALT_PD6_PD5")},
        {QStringLiteral("Serial (on USART3 PB11/PB10)"), QStringLiteral("STM32_SERIAL_USART3")},
        {QStringLiteral("Serial (on USART3 PD9/PD8)"), QStringLiteral("STM32_SERIAL_USART3_ALT_PD9_PD8")},
        {QStringLiteral("Serial (on USART4 PA0/PA1)"), QStringLiteral("STM32_SERIAL_UART4")}
    };
    if (!boots.contains(boot) || !ifaces.contains(iface))
        return QString();
    QString cfg;
    cfg += extra ? QStringLiteral("CONFIG_LOW_LEVEL_OPTIONS=y\n")
                 : QStringLiteral("# CONFIG_LOW_LEVEL_OPTIONS is not set\n");
    cfg += QStringLiteral("CONFIG_MACH_STM32=y\n");
    cfg += QStringLiteral("CONFIG_MACH_%1=y\n").arg(model);
    cfg += QStringLiteral("CONFIG_BOARD_DIRECTORY=\"stm32\"\n");
    cfg += QStringLiteral("CONFIG_MCU=\"%1\"\n").arg(models.value(model));
    cfg += QStringLiteral("CONFIG_STM32_FLASH_START_%1=y\n").arg(boots.value(boot));
    cfg += QStringLiteral("CONFIG_%1=y\n").arg(ifaces.value(iface));
    if (iface.contains(QStringLiteral("Serial")) || iface.contains(QStringLiteral("SERIAL")) ||
        iface.contains(QStringLiteral("USART"))) {
        cfg += QStringLiteral("CONFIG_SERIAL_BAUD=%1\n").arg(request.value(QStringLiteral("Baud_rate")).toString(QStringLiteral("250000")));
    }
    if (clocks.contains(clock))
        cfg += QStringLiteral("CONFIG_STM32_CLOCK_REF_%1=y\n").arg(clocks.value(clock));
    // The user-facing request does not carry a numeric reference frequency;
    // the builder resolves and validates the effective Kconfig clock.
    static const QHash<QString, QString> clockHz = {
        {QStringLiteral("8000000"), QStringLiteral("8000000")},
        {QStringLiteral("12000000"), QStringLiteral("12000000")},
        {QStringLiteral("16000000"), QStringLiteral("16000000")},
        {QStringLiteral("25000000"), QStringLiteral("25000000")},
        {QStringLiteral("1"), QStringLiteral("1")},
        {QStringLiteral("8 MHz crystal"), QStringLiteral("8000000")},
        {QStringLiteral("12 MHz crystal"), QStringLiteral("12000000")},
        {QStringLiteral("16 MHz crystal"), QStringLiteral("16000000")},
        {QStringLiteral("25 MHz crystal"), QStringLiteral("25000000")},
        {QStringLiteral("Internal clock"), QStringLiteral("1")}
    };
    if (clocks.contains(clock))
        cfg += QStringLiteral("CONFIG_CLOCK_REF_FREQ=%1\n").arg(clockHz.value(clock));
    if (extra && !request.value(QStringLiteral("GPIO_pins")).toString().isEmpty())
        cfg += QStringLiteral("CONFIG_INITIAL_PINS=\"%1\"\n").arg(request.value(QStringLiteral("GPIO_pins")).toString());
    // Derived symbols are supplied by Kconfig; the minimal selection above is
    // sufficient for the pinned builder to resolve and validate the target.
    return cfg;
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
        const QString cfg = compileKlipperConfig(params.isObject() ? params.toObject() : QJsonObject());
        if (cfg.isEmpty()) {
            respond(method, 101, QJsonValue(), QStringLiteral("simulated: unsupported STM32 compileConfig request"));
        } else {
            // Preserve the vendor's QtConfig.config side effect for the bridge
            // audit while returning the config text to the original frontend.
            QFile f(configPath());
            if (f.open(QIODevice::WriteOnly | QIODevice::Truncate | QIODevice::Text)) {
                f.write(cfg.toUtf8());
                f.close();
            }
            respond(method, 100, cfg);
        }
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
