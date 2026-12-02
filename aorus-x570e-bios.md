# Aorus X570E BIOS

## Tweaker
    
    CPU Clock Control > 100MHz
    Ratio Mode > All Cores
    Precison boost Overdrive > advanced
    Curve Optimizer > all cores
        Optimizer sign: negative
        opt magnitude: 10
    
    Advanced CPU Settings ->
        Core Perf boost > auto
        SVM mode                # virtualization
        AMD Cool&Quiet > disabled
        Global C-state control > disabled
        power supply idle control > typical current idle
        CPPC > enable
        CPPC preferred cores > enable
    
    Advanced Memory Settings ->
        Power Down Enable > Disabled
    
    CPU VCore > 1.025V
    VCore SOC > 1.025V
    DRAM Voltage > 1.35V

## Settings
    
    Platform Power ->
        after power loss, wake on lan
    
    IO Ports
        PCIe Bifurcation
        Above 4G Decoding > Enable
        Re-Size BAR Support > Enable (auto)
    
    Miscellaneous
        PCIe slot speed
        IOMMU
        Trusted computing

    AMD CBS
        
        XFR Enhancement -> 
            Precision Boost Overdrive > Manual
            FCLK Freq 1600MHz
            UCLK DIV1 MODE > UCLK == MEMCLK
            SoC/Uncore OC Mode > Enabled
        
        CPU Common Options ->
            Core Perf Boost > Auto
            Global C-State control > disabled
            Power Supply Idle Control > typical current idle
        
        UMC Common Options
            DDR4 Common Options
                DRAM Controller Configuration
                    Gear Down Mode > Enabled
                    Cmd2T > 2T
            DRAM Memory Mapping
                BankGroupSwap > Disabled
                BankGroupSwapAlt > Enabled
        
        NBIO
            IOMMU
    
    AMD Overclocking
        DDR and Infinity Fabric Frequency / Timings
            DRAM Controller Configuration
                Cmd2T > 2T
                Gear down Mode > Enabled
            Power Down Enable > Disabled
            Infinity fabric freq and dividers > 1600mhz
