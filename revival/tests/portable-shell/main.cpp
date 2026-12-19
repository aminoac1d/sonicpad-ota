// Experimental Debian-native shell for the original Creality Sonic Pad QML.
// Loads the vendor /usr/share/web/pad/main.qml with a freshly compiled
// MyClass (myclass.cpp) registered under the original MyClassType 1.0 URI.
#include "myclass.h"

#include <QGuiApplication>
#include <QQuickView>
#include <QQmlEngine>
#include <QQmlContext>
#include <QTimer>
#include <QImage>
#include <QUrl>
#include <QDir>
#include <QDebug>

int main(int argc, char **argv)
{
    QCoreApplication::setAttribute(Qt::AA_ShareOpenGLContexts);
    QGuiApplication app(argc, argv);

    qmlRegisterType<MyClass>("MyClassType", 1, 0, "MyClass");

    const QUrl url = QUrl::fromLocalFile(
        qEnvironmentVariableIsSet("SP_QML")
            ? qEnvironmentVariable("SP_QML")
            : QStringLiteral("/usr/share/web/pad/main.qml"));

    QQuickView view;
    view.setResizeMode(QQuickView::SizeRootObjectToView);
    view.resize(1024, 600);
    view.setSource(url);
    if (view.status() == QQuickView::Error) {
        qWarning() << "SP-SHELL: QML load FAILED" << url.toString();
        return 3;
    }
    qInfo() << "SP-SHELL: QML loaded" << url.toString();
    view.show();

    QTimer::singleShot(qEnvironmentVariableIntValue("SP_AUTO_QUIT_MS") ? qEnvironmentVariableIntValue("SP_AUTO_QUIT_MS") : 20000,
                       &app, [] { qInfo() << "SP-SHELL: auto quit"; QCoreApplication::exit(0); });

    if (qEnvironmentVariableIsSet("SP_SHOT")) {
        const int delay = qEnvironmentVariableIntValue("SP_SHOT_DELAY_MS")
                              ? qEnvironmentVariableIntValue("SP_SHOT_DELAY_MS")
                              : 15000;
        QTimer::singleShot(delay, &view, [&view] {
            QImage img = view.grabWindow();
            const QString path = qEnvironmentVariable("SP_SHOT");
            if (img.isNull()) {
                qWarning() << "SP-SHELL: grabWindow returned null";
            } else if (!img.save(path)) {
                qWarning() << "SP-SHELL: screenshot save failed" << path;
            } else {
                qInfo() << "SP-SHELL: screenshot saved" << path << img.size();
            }
            if (qEnvironmentVariableIsSet("SP_SHOT_ONLY"))
                QCoreApplication::exit(img.isNull() ? 5 : 0);
        });
    }

    return app.exec();
}
