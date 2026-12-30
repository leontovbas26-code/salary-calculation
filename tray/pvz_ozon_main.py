# -*- coding: utf-8 -*-
# Точка входа сборки для компьютера Ozon: собирается в PVZ-Ozon.exe.
# Эта exe работает только с пунктом Ozon и ничего не знает про другие пункты.
import pvz_tray

pvz_tray.POINT = 'ozon'

if __name__ == '__main__':
    pvz_tray.main()
