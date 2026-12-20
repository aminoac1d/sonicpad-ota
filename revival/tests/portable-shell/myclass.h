#pragma once

#include <QObject>
#include <QJsonObject>
#include <QString>

// Experimental Debian-native stand-in for the vendor C++ MyClass QML type.
// Interface and method names/signatures were recovered from the vendor binary
// (/usr/bin/qt-browser staticMetaObject at 0x45b028) and its qt_metacall table.
// Behaviour is intentionally a *simulation*: it does not touch firmware env,
// reboot, camera, Klipper or the real /mnt/UDISK.
class MyClass : public QObject
{
    Q_OBJECT
public:
    explicit MyClass(QObject *parent = nullptr);

    Q_INVOKABLE QString getConfig(const QString &key);
    Q_INVOKABLE void setConfig(const QString &key, const QString &value);
    Q_INVOKABLE bool getAdaptation();
    Q_INVOKABLE void setAdaptation(bool value);
    Q_INVOKABLE void reboot();
    Q_INVOKABLE void flipScreen();
    Q_INVOKABLE void recordLogs(const QString &text);
    Q_INVOKABLE void loadfinished();
    Q_INVOKABLE void unzip(const QString &filename, const QString &oringin);
    Q_INVOKABLE void onUrlChange(const QString &url);
    Q_INVOKABLE void setbrightness(bool state);

public slots:
    void onJsonMsg(const QJsonObject &json);
    void setLocalMachineInfo(const QJsonObject &info);

signals:
    void webMsgEvent(const QJsonObject &json);
    void qmlMsgEvent(const QJsonObject &json);
    void msgEvent(const QString &msg);

private:
    QString stateDir() const;
    QString storagePath() const;
    QString configPath() const;
    QString logPath() const;
    QString compileKlipperConfig(const QJsonObject &request) const;
    void respond(const QString &method, int code, const QJsonValue &data = QJsonValue(), const QString &msg = QString());
    void saveStorage(const QJsonObject &obj);

    bool m_adaptation = false;
    QJsonObject m_localMachineInfo;
    QString m_lastUrl;
};
