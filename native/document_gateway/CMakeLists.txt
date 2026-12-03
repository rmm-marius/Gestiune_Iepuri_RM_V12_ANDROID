cmake_minimum_required(VERSION 3.21)
project(document_gateway LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)

find_package(Qt6 6.12 REQUIRED COMPONENTS Core)
find_package(Qt6 6.12 REQUIRED COMPONENTS CorePrivate)

add_library(document_gateway SHARED
    document_gateway.cpp
    document_gateway.h
)

target_link_libraries(document_gateway PRIVATE
    Qt6::Core
    Qt6::CorePrivate
)

target_compile_definitions(document_gateway PRIVATE
    QT_NO_KEYWORDS
)

set_target_properties(document_gateway PROPERTIES
    OUTPUT_NAME document_gateway
    CXX_VISIBILITY_PRESET hidden
    VISIBILITY_INLINES_HIDDEN YES
)
