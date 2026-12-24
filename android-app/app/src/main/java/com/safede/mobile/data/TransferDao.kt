package com.safede.mobile.data

import androidx.room.Dao
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.PrimaryKey
import androidx.room.Query
import kotlinx.coroutines.flow.Flow

@Entity(tableName = "transfer_history")
data class TransferHistoryEntity(
    @PrimaryKey val id: String,
    val fileName: String,
    val sizeBytes: Long,
    val destinationLabel: String,
    val status: String,
    val verified: Boolean,
    val deletionOutcome: String,
    val sha256: String?,
    val timestampMillis: Long
)

@Dao
interface TransferDao {
    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(entry: TransferHistoryEntity)

    @Query("SELECT * FROM transfer_history ORDER BY timestampMillis DESC LIMIT 200")
    fun observeHistory(): Flow<List<TransferHistoryEntity>>

    @Query("SELECT COALESCE(SUM(sizeBytes), 0) FROM transfer_history WHERE deletionOutcome = 'Deleted'")
    fun observeTotalFreedBytes(): Flow<Long>
}
