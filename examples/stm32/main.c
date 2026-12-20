/* Minimal course fixture. The IOC describes proposed communication interfaces. */
#define REG32(address) (*(volatile unsigned long *)(address))
#define RCC_APB2ENR REG32(0x40021018UL)
#define GPIOC_CRH REG32(0x40011004UL)
#define GPIOC_BSRR REG32(0x40011010UL)

static void MX_GPIO_Init(void)
{
    RCC_APB2ENR |= (1UL << 4);
    GPIOC_CRH = (GPIOC_CRH & ~(15UL << 20)) | (2UL << 20);
    GPIOC_BSRR = 1UL << 13;
}

int app_main(void);

int app_main(void)
{
    MX_GPIO_Init();
    for (;;) { }
}
