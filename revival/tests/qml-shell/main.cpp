// Phase 0A proof harness: a Debian-buildable shell that loads the vendor's
// /usr/share/web/pad/main.qml. It is not a product; it isolates
// "can the original Creality QML UI be rebuilt/executed on Debian?".
#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QUrl>
#include <QDebug>
#include <QtWebEngine/qtwebengineglobal.h>

int main(int argc, char **argv)
{
    QGuiApplication app(argc, argv);
    QtWebEngine::initialize();     // before the QML engine creates WebEngine views

    const QUrl url = QUrl::fromLocalFile(
        qEnvironmentVariableIsSet("SP_QML")
            ? qEnvironmentVariable("SP_QML")
            : QStringLiteral("main.qml"));

    QQmlApplicationEngine engine;
    QObject::connect(&engine, &QQmlApplicationEngine::objectCreated,
                     &app, [url](QObject *obj, const QUrl &objUrl) {
        if (!obj && url == objUrl) {
            qWarning() << "SP-SHELL: QML load FAILED for" << objUrl.toString();
            QCoreApplication::exit(3);
        } else if (obj) {
            qWarning() << "SP-SHELL: QML object created for" << objUrl.toString();
        }
    }, Qt::QueuedConnection);

    qWarning() << "SP-SHELL: loading" << url.toString();
    engine.load(url);
    if (engine.rootObjects().isEmpty()) {
        qWarning() << "SP-SHELL: no root objects";
        return 4;
    }
    return 0;
}
