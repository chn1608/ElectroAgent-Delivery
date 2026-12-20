                PRESERVE8
                THUMB
                AREA RESET, DATA, READONLY
                EXPORT __Vectors
                EXPORT Reset_Handler
                IMPORT app_main
__Vectors       DCD 0x20005000
                DCD Reset_Handler
                AREA |.text|, CODE, READONLY
                ENTRY
Reset_Handler   PROC
                B app_main
                ENDP
                END
