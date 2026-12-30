# -*- coding: utf-8 -*-
# Точка входа сборки для компьютера Wildberries: собирается в PVZ-WB.exe.
# Эта exe работает только с пунктом WB и ничего не знает про другие пункты.
import pvz_tray

pvz_tray.POINT = 'wb'

if __name__ == '__main__':
    pvz_tray.main()
