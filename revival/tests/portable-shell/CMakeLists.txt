cmake_minimum_required(VERSION 3.16)
project(sp_portable_shell LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_AUTOMOC ON)

find_package(Qt5 5.12 REQUIRED COMPONENTS Core Gui Qml Quick WebEngine WebEngineWidgets WebChannel QuickControls2)
find_package(Qt5QuickControls2 REQUIRED)

add_executable(sp_shell main.cpp myclass.cpp myclass.h)
target_link_libraries(sp_shell PRIVATE
    Qt5::Core Qt5::Gui Qt5::Qml Qt5::Quick
    Qt5::WebEngine Qt5::WebEngineWidgets Qt5::WebChannel Qt5::QuickControls2)
