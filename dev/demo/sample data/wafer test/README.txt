Invented files to try the wafer test, written by: python -m dev.demo.make_wafer_samples

lot_A17.stdf      File > Import from file. Then Analysis > Part Average Testing: the columns come cast.
                  For the specification, import the file's "Tests" dataset too and name that table.
                  Wafer Map: x, y, z = Die X, Die Y, Hard bin; Value is: A bin number; x and y are: Die
                  indices; die 10 x 10 mm; centre column and row 15.
defects_W02.csv   Import, scatter x_mm against y_mm, then Analysis > Wafer Map (defects; die 10 x 10 mm).
defects_W02.klarf The same defects as KLARF 1.2: File > Import from file, then scatter x_mm against y_mm and
                  Wafer Map, as for the CSV.
