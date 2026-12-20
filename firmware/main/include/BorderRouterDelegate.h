#pragma once

#include <platform/OpenThread/GenericThreadBorderRouterDelegate.h>

// SDK 的 delegate 假定 Thread 网络只经 Matter 下发:配网完成时还没有网络,就记下“未确认”,
// 之后每次开机或 fail-safe 超时都清空 Active Dataset,连 REST 接口建的网络一起清掉。
// 这里让确认和回滚只针对 Matter 自己下发的那一次。
class BorderRouterDelegate : public chip::app::Clusters::ThreadBorderRouterManagement::GenericOpenThreadBorderRouterDelegate
{
    using Base = chip::app::Clusters::ThreadBorderRouterManagement::GenericOpenThreadBorderRouterDelegate;

public:
    explicit BorderRouterDelegate(chip::PersistentStorageDelegate * storage) : Base(storage), mStorage(storage) {}

    CHIP_ERROR CommitActiveDataset() override
    {
        // SetActiveDataset 会先写下“未确认”;没有这条记录,说明没有要确认的东西
        return IsUnconfirmed() ? Base::CommitActiveDataset() : CHIP_NO_ERROR;
    }

    CHIP_ERROR RevertActiveDataset() override
    {
        CHIP_ERROR err = Base::RevertActiveDataset();
        if (err == CHIP_NO_ERROR && IsUnconfirmed())
        {
            // 回滚完成后删掉记录,之后建的网络不受影响
            err = mStorage->SyncDeleteKeyValue(kFailsafeActiveDatasetConfigured);
        }
        return err;
    }

private:
    bool IsUnconfirmed()
    {
        bool configured = true;
        uint16_t size   = sizeof(configured);
        CHIP_ERROR err  = mStorage->SyncGetKeyValue(kFailsafeActiveDatasetConfigured, &configured, size);
        return err == CHIP_NO_ERROR && !configured;
    }

    chip::PersistentStorageDelegate * mStorage;
};
